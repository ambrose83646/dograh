#!/usr/bin/env bash
# Daily backup of the live database. Installed by cron on the server:
#   /etc/cron.d/danadial-backup
#
# A backup that cannot be read is not kept, and old backups are removed only
# after a new one is good. So a failure never leaves the server with fewer
# good backups than before.
#
# Offsite copy: when /etc/danadial-backup/r2.curl and r2.url are there, the
# new backup also goes to Cloudflare R2. The copy is read back and compared
# before old copies are removed there. A failed copy keeps the local backup
# and makes the script fail, so the log shows it.
#   r2.curl  curl config with the keys:  user = "<key id>:<secret>"
#   r2.url   the bucket address:         https://<account>.r2.cloudflarestorage.com/<bucket>
set -euo pipefail

DIR=/opt/backups/daily
KEEP_DAYS=14
COMPOSE_DIR=/opt/dograh/deploy/platform
R2_DIR=${R2_DIR:-/etc/danadial-backup}

mkdir -p "$DIR"
chmod 700 /opt/backups "$DIR"
cd "$COMPOSE_DIR"

name="danadial-$(date -u +%Y%m%d-%H%M).dump"
new="$DIR/.$name.part"
trap 'rm -f "$new"' EXIT

docker compose exec -T postgres pg_dump -U postgres -d postgres -Fc > "$new"
# The archive must have a table of contents with the users table in it.
contents=$(docker compose exec -T postgres pg_restore --list < "$new")
grep -q "TABLE DATA public users " <<< "$contents" || {
  echo "$(date -u +%FT%TZ) the new backup has no users table" >&2
  exit 1
}

chmod 600 "$new"
mv "$new" "$DIR/$name"
find "$DIR" -name 'danadial-*.dump' -mtime +"$KEEP_DAYS" -delete
local_note="$name $(stat -c %s "$DIR/$name") bytes, $(ls "$DIR" | wc -l) kept"

if [[ ! -f "$R2_DIR/r2.curl" || ! -f "$R2_DIR/r2.url" ]]; then
  echo "$(date -u +%FT%TZ) ok $local_note, no offsite copy configured"
  exit 0
fi

url=$(tr -d '[:space:]' < "$R2_DIR/r2.url")
empty_sha=e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855
r2() {
  curl --silent --show-error --fail --max-time 600 --config "$R2_DIR/r2.curl" \
    --aws-sigv4 "aws:amz:auto:s3" "$@"
}
offsite_failed() {
  echo "$(date -u +%FT%TZ) OFFSITE COPY FAILED ($1). The local backup is good: $local_note" >&2
  exit 1
}

sha=$(sha256sum "$DIR/$name" | cut -d' ' -f1)
r2 -H "x-amz-content-sha256: $sha" -T "$DIR/$name" -o /dev/null "$url/$name" \
  || offsite_failed "upload"
# Read the copy back. Only an identical copy counts.
back=$(r2 -H "x-amz-content-sha256: $empty_sha" "$url/$name" | sha256sum | cut -d' ' -f1) \
  || offsite_failed "read back"
[[ "$back" == "$sha" ]] || offsite_failed "the copy is different from the backup"

# Remove offsite copies older than KEEP_DAYS. Only names that this script makes.
cutoff="danadial-$(date -u -d "-$KEEP_DAYS days" +%Y%m%d-%H%M).dump"
listing=$(r2 -H "x-amz-content-sha256: $empty_sha" "$url?list-type=2&prefix=danadial-") \
  || offsite_failed "list"
kept=0
while read -r key; do
  [[ "$key" =~ ^danadial-[0-9]{8}-[0-9]{4}\.dump$ ]] || continue
  if [[ "$key" < "$cutoff" ]]; then
    r2 -X DELETE -H "x-amz-content-sha256: $empty_sha" -o /dev/null "$url/$key" \
      || offsite_failed "delete $key"
  else
    kept=$((kept + 1))
  fi
done < <(grep -o '<Key>[^<]*</Key>' <<< "$listing" | sed 's/<[^>]*>//g')

echo "$(date -u +%FT%TZ) ok $local_note, offsite copy ok, $kept kept offsite"
