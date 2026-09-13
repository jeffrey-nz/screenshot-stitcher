#!/usr/bin/env bash
# Copy screenshots off the macOS Desktop into a working directory.
#
# Terminals usually lack TCC permission for ~/Desktop, so `ls ~/Desktop` fails
# with "Operation not permitted" even though the files are readable. Finder has
# that permission, so we ask Finder to do the copy for us.
#
#   ./grab-desktop.sh <dest-dir> [filename-prefix]
#
# Files are renamed s01.png, s02.png ... in Desktop order, which keeps the
# scroll order intact and avoids spaces in filenames.
set -euo pipefail

DEST="${1:?usage: grab-desktop.sh <dest-dir> [filename-prefix]}"
PREFIX="${2:-Screenshot}"
mkdir -p "$DEST"
DEST="$(cd "$DEST" && pwd)"

osascript <<EOF >/dev/null
set dest to POSIX file "$DEST" as alias
tell application "Finder"
  set matches to (every file of desktop whose name starts with "$PREFIX")
  if (count of matches) is 0 then error "no files on Desktop starting with '$PREFIX'"
  duplicate matches to dest with replacing
end tell
EOF

# Normalise names, oldest first, preserving mtime so time-grouping still works.
i=1
while IFS= read -r f; do
  printf -v new '%s/s%02d.%s' "$DEST" "$i" "${f##*.}"
  [ "$f" = "$new" ] || mv "$f" "$new"
  i=$((i + 1))
done < <(find "$DEST" -maxdepth 1 -type f \
           \( -iname '*.png' -o -iname '*.jpg' -o -iname '*.jpeg' \) \
           -print0 | xargs -0 stat -f '%m %N' | sort -n | cut -d' ' -f2-)

rm -f "$DEST/.DS_Store"
echo "copied $((i - 1)) file(s) to $DEST"
ls -1 "$DEST"
