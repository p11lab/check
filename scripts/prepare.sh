#!/usr/bin/env bash
# What is tested, under which name, and with which earlier revisions it is compared.
. "${BASH_SOURCE%/*}/common.sh"

[[ -n "$P11LAB_MODULE" ]] || fail "module is empty: give the path of the PKCS #11 module"
case "$P11LAB_SAVE_BASELINE" in
  auto | true | false) ;;
  *) fail "save-baseline must be auto, true or false, not '$P11LAB_SAVE_BASELINE'" ;;
esac

# commit REVISION: its complete SHA, or nothing.
commit() { git rev-parse --verify --quiet --end-of-options "$1^{commit}" || true; }

head=$(commit HEAD)
if [[ -z "$head$P11LAB_SHA" && -e .git ]]; then
  fail "git cannot read the checkout, so the tested commit is not known: give it as sha"
fi
tested=$(tr 'A-F' 'a-f' <<< "${P11LAB_SHA:-${head:-$GITHUB_SHA}}")
[[ "$tested" =~ ^[0-9a-f]{40,64}$ ]] || fail "sha must be a complete commit SHA, not '$tested'"

# Without an id, the job, its matrix values and the number of the call make the name. The cache
# key has more, so that two checks never share a baseline.
matrix=$P11LAB_MATRIX
[[ "$matrix" != null ]] || matrix=
if [[ -n "$P11LAB_ID" ]]; then
  id=$P11LAB_ID
  [[ "$id" =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,62}$ ]] ||
    fail "id must start with a letter or digit and have up to 63 letters, digits, '.', '_' or '-'"
  target=
else
  call=${GITHUB_ACTION#__p11lab_check}
  id=$(slug "$GITHUB_JOB $matrix ${call#__self}")
  if ((${#id} > 63)); then id="${id:0:46}-$(short_hash "$id")"; fi
  # A URI can have a PIN behind its "?", and a cache key is no secret.
  target="${GITHUB_WORKFLOW_REF%@*} $P11LAB_MODULE ${P11LAB_TARGET%%\?*}"
fi
identity="$id-$(short_hash "$id" "$matrix" "$target" "$P11LAB_SELECTION")"

# The cache finds a report by its path too: it must be the same in each run.
root="${RUNNER_TEMP:?}/p11lab-check"
reports="$root/reports/$identity"
mkdir -p "$reports"
mkdir "$reports/$tested" || fail "this job has already checked $id: give each call its own id"
output report-dir "$reports/$tested"
output id "$id"
output sha "$tested"
output cache-key "p11lab-check-1-$RUNNER_OS-$RUNNER_ARCH-$identity"
output vectors-dir "$root/vectors/$(slug "$P11LAB_SOURCES")"

# newest_release LINE: "SHA TAG" of the highest vX.Y.Z, in the line 3.5 if that is given. Never
# the tested revision, and for a tag under test nothing newer than this tag.
newest_release() {
  local built=
  if [[ "$GITHUB_REF_TYPE" == tag && "$GITHUB_REF_NAME" =~ ^v?[0-9]+\.[0-9]+\.[0-9]+ ]]; then
    built=${GITHUB_REF_NAME#v}
  fi
  git for-each-ref --format='%(objectname) %(*objectname) %(refname:strip=2)' refs/tags |
    awk -v line="$1" -v built="$built" -v tested="$tested" '
      function rank(version, part) {
        split(version, part, ".")
        return part[1] * 1e10 + part[2] * 1e5 + part[3]
      }
      BEGIN { best = -1 }
      {
        version = $NF
        sub(/^v/, "", version)
        if (version !~ /^[0-9]+\.[0-9]+\.[0-9]+$/ || $(NF - 1) == tested) next
        if (line != "" && index(version, line ".") != 1) next
        if (built != "" && rank(version) >= rank(built)) next
        if (rank(version) > best) { best = rank(version); found = $(NF - 1) " " $NF }
      }
      END { print found }'
}

# resolve INPUT REFERENCE: the exact revision or the reason why there is none, never a neighbour.
resolve() {
  local reference=$2 name=$2 sha='' folder='' missing='' line
  case "$reference" in
    '') return ;;
    base)
      name=${P11LAB_BASE_NAME#refs/heads/}
      sha=$P11LAB_BASE_SHA
      if [[ -z "${sha//0/}" ]]; then sha="" missing="this $GITHUB_EVENT_NAME event has no base"; fi
      ;;
    branch:?*)
      name=${reference#branch:}
      sha=$(commit "refs/remotes/origin/$name")
      [[ -n "$sha" ]] || missing="branch $name is not in this checkout"
      ;;
    tag:?*)
      name=${reference#tag:}
      sha=$(commit "refs/tags/$name")
      [[ -n "$sha" ]] || missing="tag $name is not in this checkout"
      ;;
    release | release:*)
      line=${reference#release} line=${line#:} line=${line%.x}
      if [[ "$line" =~ ^([0-9]+(\.[0-9]+)?)?$ ]]; then
        read -r sha name <<< "$(newest_release "$line")"
        [[ -n "$sha" ]] || name=$reference missing="no earlier release tag in this checkout"
      else
        missing="$reference is no line of releases such as release:3.5.x"
      fi
      ;;
    *)
      folder=$reference name=${reference#./}
      [[ -e "$folder" ]] || missing="there is no folder $folder, and it is none of base, \
branch:NAME, tag:NAME, release and release:X.Y.x"
      ;;
  esac
  if [[ "$missing" == *"this checkout" && "$(git rev-parse --is-shallow-repository)" == true ]]; then
    missing="$missing: the clone is shallow, set fetch-depth: 0 for actions/checkout"
  elif [[ -n "$sha" && "$sha" == "$tested" ]]; then
    missing="it is the tested revision itself"
  elif [[ -n "$sha" ]]; then
    folder="$reports/$sha"
  fi
  if [[ -n "$missing" ]]; then folder=; fi
  output "$1-name" "$name"
  output "$1-sha" "$sha"
  output "$1-dir" "$folder"
  output "$1-missing" "$missing"
}
resolve baseline "$P11LAB_BASELINE"
resolve since "$P11LAB_SINCE"
