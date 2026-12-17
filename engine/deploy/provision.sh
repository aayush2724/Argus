#!/usr/bin/env bash
# Provision, verify, qualify and roll back the argus-runner host runtime (option C).
#
#   provision.sh preflight
#   provision.sh provision
#   provision.sh deploy BUNDLE_DIR PINNED_SHA256SUMS_DIGEST
#   provision.sh verify
#   provision.sh qualify [--oom]
#   provision.sh rollback
#   provision.sh rollback-verify
#
# Runs as root for real provisioning. With ARGUS_REHEARSAL_ROOT=DIR it runs unprivileged
# (refuses root): file operations happen under DIR, account operations are recorded in
# DIR/rehearsal.log instead of executed, and qualification runs as the invoking user.
# Every check fails closed: any unmet expectation stops the step with a non-zero exit.
# Rollback removes only resources recorded in the creation ledger, each re-identified first.
set -Eeuo pipefail
umask 022
export LC_ALL=C PATH=/usr/bin:/bin

ACCOUNT=argus-runner
SUB_START=165536
SUB_COUNT=65536
WORKLOAD_ID=$((SUB_START + 65534))          # must equal workload-identity.json
SUB_RANGE=$SUB_START-$((SUB_START + SUB_COUNT - 1))
SEMGREP=semgrep-1.189.0

R=${ARGUS_REHEARSAL_ROOT:-}
OPT=$R/opt/argus
LEDGER_DIR=$R/var/lib/argus-provision
LEDGER=$LEDGER_DIR/ledger
HOME_DIR=/var/lib/$ACCOUNT

die() { echo "provision: FAILED: $*" >&2; exit 1; }
say() { echo "provision: $*"; }
trap 'die "step ${STEP:-?} stopped at line $LINENO"' ERR

rehearsal() { [[ -n $R ]]; }
# Account operations: executed for real, or only recorded in rehearsal.
priv() {
    if rehearsal; then echo "would run: $*" >>"$R/rehearsal.log"; else "$@"; fi
}
ledger_add() { echo "$*" >>"$LEDGER"; }
ledger_get() { awk -v k="$1" '$1 == k { $1 = ""; sub(/^ /, ""); print }' "$LEDGER" 2>/dev/null; }

require_identity() {
    if rehearsal; then
        [[ $EUID -ne 0 ]] || die "rehearsal refuses to run as root"
        [[ $R = /* && -d $R && ! -L $R ]] || die "ARGUS_REHEARSAL_ROOT must be an existing real directory"
    else
        [[ $EUID -eq 0 ]] || die "run as root (or set ARGUS_REHEARSAL_ROOT to rehearse)"
    fi
}

subid_lines() {  # FILE -> lines that overlap our range or name the account
    awk -F: -v a="$ACCOUNT" -v s="$SUB_START" -v c="$SUB_COUNT" \
        '$1 == a || ($2 < s + c && s < $2 + $3) { print }' "$1"
}

account_uid() { getent passwd "$ACCOUNT" | cut -d: -f3; }

check_host() {
    local tool
    for tool in systemd-run systemctl bwrap unshare nsenter newuidmap git uv \
                /usr/bin/python3.14 sha256sum tar getent; do
        command -v "$tool" >/dev/null || die "required tool missing: $tool"
    done
    if ! { [[ -u $(command -v newuidmap) ]] \
           || getcap "$(command -v newuidmap)" 2>/dev/null | grep -q cap_setuid; }; then
        die "newuidmap has neither setuid nor cap_setuid"
    fi
    local kernel_userns
    kernel_userns=$(cat /proc/sys/user/max_user_namespaces)
    [[ $kernel_userns -gt 0 ]] || die "user namespaces disabled"
    for tool in /etc/subuid /etc/subgid; do [[ -f $tool ]] || die "$tool missing"; done
}

step_preflight() {
    require_identity
    check_host
    if getent passwd "$ACCOUNT" >/dev/null; then die "account $ACCOUNT already exists"; fi
    if getent group "$ACCOUNT" >/dev/null; then die "group $ACCOUNT already exists"; fi
    if [[ -e $HOME_DIR ]]; then die "$HOME_DIR already exists"; fi
    if [[ -e /opt/argus ]]; then die "/opt/argus already exists"; fi
    if [[ -e /var/lib/argus-provision ]]; then die "/var/lib/argus-provision already exists"; fi
    if [[ -e /var/lib/systemd/linger/$ACCOUNT ]]; then die "linger entry for $ACCOUNT already exists"; fi
    local f
    for f in /etc/subuid /etc/subgid; do
        [[ -z $(subid_lines "$f") ]] || die "$f: range $SUB_RANGE or $ACCOUNT already allocated"
    done
    if ps -eo uid= | awk -v s="$SUB_START" -v c="$SUB_COUNT" '$1 >= s && $1 < s + c' | grep -q .; then
        die "processes already run inside $SUB_RANGE"
    fi
    if rehearsal; then
        [[ ! -e $OPT && ! -e $LEDGER_DIR ]] || die "rehearsal root already provisioned"
    fi
    say "preflight passed: tools present, $ACCOUNT absent, $SUB_RANGE free, no processes in it"
}

step_provision() {
    step_preflight
    install -d -m 0700 "$LEDGER_DIR"
    : >"$LEDGER"; chmod 0600 "$LEDGER"
    ledger_add pre-subuid "$(sha256sum </etc/subuid | cut -d' ' -f1)"
    ledger_add pre-subgid "$(sha256sum </etc/subgid | cut -d' ' -f1)"
    # System account: no auto-allocated subordinate IDs, no password, no login shell.
    priv useradd --system --user-group --no-create-home --home-dir "$HOME_DIR" \
        --shell /usr/bin/nologin --comment "Argus bounded runtime" "$ACCOUNT"
    if rehearsal; then
        ledger_add account "$ACCOUNT rehearsal"
    else
        ledger_add account "$ACCOUNT $(account_uid)"
        for f in /etc/subuid /etc/subgid; do
            [[ -z $(subid_lines "$f") ]] || die "$f: useradd allocated IDs for $ACCOUNT"
        done
    fi
    priv usermod --add-subuids "$SUB_RANGE" --add-subgids "$SUB_RANGE" "$ACCOUNT"
    ledger_add subids "$SUB_RANGE"
    priv install -d -m 0700 -o "$ACCOUNT" -g "$ACCOUNT" "$HOME_DIR"
    ledger_add home "$HOME_DIR"
    priv loginctl enable-linger "$ACCOUNT"
    ledger_add linger "$ACCOUNT"
    rehearsal || check_account
    say "provisioned $ACCOUNT with subordinate range $SUB_RANGE (workload host ID $WORKLOAD_ID)"
}

check_account() {
    local uid line f
    uid=$(account_uid) || die "$ACCOUNT missing"
    [[ $uid == "$(ledger_get account | cut -d' ' -f2)" ]] || die "$ACCOUNT UID differs from ledger"
    [[ $(getent passwd "$ACCOUNT" | cut -d: -f7) == /usr/bin/nologin ]] || die "$ACCOUNT has a login shell"
    passwd -S "$ACCOUNT" | awk '{ exit !($2 == "L" || $2 == "LK" || $2 == "NP") }' \
        || die "$ACCOUNT has a usable password"
    id -nG "$ACCOUNT" | grep -qx "$ACCOUNT" || die "$ACCOUNT belongs to supplementary groups"
    for f in /etc/subuid /etc/subgid; do
        line=$(subid_lines "$f")
        [[ $line == "$ACCOUNT:$SUB_START:$SUB_COUNT" ]] || die "$f: expected exactly $ACCOUNT:$SUB_START:$SUB_COUNT"
    done
    [[ $(stat -c '%u %a' "$HOME_DIR") == "$uid 700" ]] || die "$HOME_DIR owner or mode wrong"
    [[ -e /var/lib/systemd/linger/$ACCOUNT ]] || die "linger not enabled"
    local i
    for i in $(seq 50); do
        [[ -S /run/user/$uid/bus ]] && break
        sleep 0.2
    done
    systemctl is-active --quiet "user@$uid.service" || die "user manager for $ACCOUNT not active"
    [[ -S /run/user/$uid/bus ]] || die "user bus for $ACCOUNT missing"
    sudo_rules=$(grep -rls "^[^#]*\b$ACCOUNT\b" /etc/sudoers /etc/sudoers.d 2>/dev/null || true)
    [[ -z $sudo_rules ]] || die "$ACCOUNT appears in sudoers: $sudo_rules"
}

step_deploy() {
    require_identity
    local bundle=${1:?usage: deploy BUNDLE_DIR PINNED_DIGEST} pin=${2:?usage: deploy BUNDLE_DIR PINNED_DIGEST}
    [[ -f $LEDGER ]] || die "run provision first"
    [[ ! -e $OPT ]] || die "$OPT exists; roll back before redeploying"
    [[ $(sha256sum "$bundle/SHA256SUMS" | cut -d' ' -f1) == "$pin" ]] || die "SHA256SUMS does not match the pinned digest"
    (cd "$bundle" && sha256sum --check --strict --quiet SHA256SUMS) || die "bundle checksum mismatch"
    local stage tarball
    stage=$(mktemp -d "$LEDGER_DIR/stage.XXXXXX")
    for tarball in engine semgrep wheels; do
        # Only regular files and directories, no absolute or parent-relative names.
        if tar -tvf "$bundle/$tarball.tar" | awk '{ print substr($1, 1, 1) }' | grep -qv '^[-d]$'; then
            die "$tarball.tar holds a non-regular member"
        fi
        if tar -tf "$bundle/$tarball.tar" | grep -Eq '^/|(^|/)\.\.(/|$)'; then
            die "$tarball.tar holds an unsafe path"
        fi
    done
    install -d -m 0755 "$OPT" "$OPT/engine" "$OPT/$SEMGREP"
    ledger_add tree "$OPT $pin"
    tar -x -p --no-same-owner -C "$OPT/engine" -f "$bundle/engine.tar"
    tar -x -p --no-same-owner -C "$OPT/$SEMGREP" -f "$bundle/semgrep.tar"
    chmod 0555 "$OPT/$SEMGREP"
    tar -x -p --no-same-owner -C "$stage" -f "$bundle/wheels.tar"
    install -m 0444 "$bundle/requirements.txt" "$bundle/SHA256SUMS" "$OPT/"
    (cd "$OPT/engine" && find . -type f -print0 | sort -z | xargs -0 sha256sum) \
        | sed 's|  \./|  |' >"$OPT/DEPLOYED-FILES.txt"
    # Offline, hash-checked, no source builds, no network; caches stay in the stage.
    UV_CACHE_DIR=$stage/cache UV_NO_CONFIG=1 UV_PYTHON_DOWNLOADS=never \
        uv venv --quiet --python /usr/bin/python3.14 --no-project "$OPT/venv"
    UV_CACHE_DIR=$stage/cache UV_NO_CONFIG=1 UV_PYTHON_DOWNLOADS=never \
        uv pip sync --quiet --offline --no-index --find-links "$stage/wheels" --require-hashes \
        --no-build --link-mode copy --python "$OPT/venv/bin/python" "$OPT/requirements.txt"
    rm -rf "$stage"
    chmod -R go-w "$OPT"
    echo "$pin" >"$OPT/RELEASE"
    chmod 0444 "$OPT/RELEASE" "$OPT/DEPLOYED-FILES.txt"
    say "deployed release $pin to $OPT"
    step_verify
}

step_verify() {
    require_identity
    local owner
    owner=$(rehearsal && id -u || echo 0)
    [[ -f $OPT/RELEASE ]] || die "no deployed release"
    [[ $(ledger_get tree | cut -d' ' -f2) == "$(cat "$OPT/RELEASE")" ]] || die "release differs from ledger"
    if find "$OPT" ! -user "$owner" -print -quit | grep -q .; then die "$OPT has entries not owned by UID $owner"; fi
    if find "$OPT" ! -type l -perm /022 -print -quit | grep -q .; then die "$OPT has group- or world-writable entries"; fi
    if find "$OPT" ! -type f ! -type d ! -path "$OPT/venv/*" -print -quit | grep -q .; then
        die "$OPT holds links or special files outside the venv"
    fi
    (cd "$OPT/engine" && sha256sum --check --strict --quiet "$OPT/DEPLOYED-FILES.txt") || die "engine files changed"
    [[ $(find "$OPT/engine" -type f | wc -l) == $(wc -l <"$OPT/DEPLOYED-FILES.txt") ]] || die "extra engine files"
    (cd "$OPT/engine" && env -i PATH=/usr/bin:/bin LC_ALL=C PYTHONDONTWRITEBYTECODE=1 \
        "$OPT/venv/bin/python" -m argus.scanner.artifact verify "$OPT/$SEMGREP" -) >/dev/null \
        || die "Semgrep artifact verification failed"
    if find "$OPT/engine" -name '__pycache__' -print -quit | grep -q .; then die "bytecode caches in engine tree"; fi
    if rehearsal; then
        say "verify passed (rehearsal: account checks are not applicable; planned operations in $R/rehearsal.log)"
        return
    fi
    check_account
    local uid identity
    uid=$(account_uid)
    identity=$(as_runner "$OPT/venv/bin/python" -I -c \
        'import sys; sys.path.insert(0, "."); from argus.runtime.identity import resolve_identity as r; i = r(); print(i.mode, i.host_uid, i.host_gid)')
    [[ $identity == "subordinate $WORKLOAD_ID $WORKLOAD_ID" ]] || die "workload identity resolves to: $identity"
    say "verify passed: release, files, artifact, account, subordinate range, user manager, identity"
}

as_runner() {  # run in the deployed engine as the runtime account, with a cleared environment
    local uid
    uid=$(account_uid)
    (cd "$OPT/engine" && runuser -u "$ACCOUNT" -- env -i HOME="$HOME_DIR" PATH=/usr/bin:/bin LC_ALL=C \
        XDG_RUNTIME_DIR=/run/user/$uid PYTHONDONTWRITEBYTECODE=1 "$@")
}

step_qualify() {
    require_identity
    step_verify
    local marker=() log
    [[ ${1:-} == --oom ]] && marker=(-m oom)
    log=$LEDGER_DIR/qualify-$(date -u +%Y%m%dT%H%M%SZ)${1:+-oom}.log
    local pytest=("$OPT/venv/bin/python" -m pytest -q -p no:cacheprovider "${marker[@]}")
    if rehearsal; then
        # Account mode, then option C on one UID from the operator's own subordinate range.
        local start dev_uid
        start=$(awk -F: -v u="$(id -un)" '$1 == u { print $2; exit }' /etc/subuid)
        [[ -n $start ]] || die "operator has no subordinate range for the option C rehearsal"
        dev_uid=$((start + 65535))
        local env=(env -i HOME="$HOME" PATH=/usr/bin:/bin LC_ALL=C PYTHONDONTWRITEBYTECODE=1
                   XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
                   ARGUS_REQUIRE_LIVE=1 ARGUS_SEMGREP_ARTIFACT="$OPT/$SEMGREP")
        if ! (cd "$OPT/engine" && "${env[@]}" "${pytest[@]}" \
                && "${env[@]}" ARGUS_DEV_SUBORDINATE_UID="$dev_uid" "${pytest[@]}") 2>&1 \
                | tee "$log"; then
            die "qualification failed; log: $log"
        fi
    else
        local base
        base=$(runuser -u "$ACCOUNT" -- mktemp -d "$HOME_DIR/qualify.XXXXXX")
        local ok=1
        as_runner ARGUS_REQUIRE_LIVE=1 ARGUS_SEMGREP_ARTIFACT="$OPT/$SEMGREP" "${pytest[@]}" \
            --basetemp="$base/t" 2>&1 | tee "$log" || ok=0
        # Sealed snapshots are read-only (0555/0444) while tests run. Only after the tests
        # have ended, and only inside this exact directory, restore owner write for removal.
        runuser -u "$ACCOUNT" -- chmod -R u+w -- "$base"
        runuser -u "$ACCOUNT" -- rm -rf -- "$base"
        if [[ $ok -ne 1 ]]; then die "qualification failed; log: $log"; fi
    fi
    if grep -Eq '(^| )[0-9]+ skipped' "$log"; then die "live tests were skipped; not a qualification"; fi
    say "qualification passed; log: $log (copy it to the evidence store before rollback)"
}

step_rollback() {
    require_identity
    [[ -f $LEDGER ]] || die "no ledger at $LEDGER: nothing this procedure created is recorded"
    local tree uid=""
    tree=$(ledger_get tree)
    if [[ -n $tree ]]; then
        if [[ -e $OPT/RELEASE && $(cat "$OPT/RELEASE") != "${tree#* }" ]]; then
            die "$OPT holds another release; not removing"
        fi
        if [[ -e $OPT ]]; then chmod -R u+w -- "$OPT"; fi  # read-only artifact dirs
        rm -rf -- "$OPT"
    fi
    if [[ -n $(ledger_get linger) ]]; then
        priv loginctl disable-linger "$ACCOUNT"
    fi
    if [[ -n $(ledger_get account) ]] && ! rehearsal; then
        uid=$(account_uid) || die "$ACCOUNT vanished outside this procedure"
        [[ $uid == "$(ledger_get account | cut -d' ' -f2)" ]] || die "$ACCOUNT UID differs from ledger"
        systemctl stop "user@$uid.service" || true
        loginctl terminate-user "$ACCOUNT" 2>/dev/null || true
        sleep 1
        if ps -eo uid= | awk -v a="$uid" -v w="$WORKLOAD_ID" '$1 == a || $1 == w' | grep -q .; then
            die "processes of $ACCOUNT or its workload ID remain; not removing the account"
        fi
    fi
    if [[ -n $(ledger_get home) ]]; then
        if rehearsal; then priv rm -rf -- "$HOME_DIR"
        elif [[ -e $HOME_DIR ]]; then
            [[ $(stat -c %u "$HOME_DIR") == "$uid" ]] || die "$HOME_DIR not owned by the recorded UID"
            rm -rf -- "$HOME_DIR"
        fi
    fi
    if [[ -n $(ledger_get subids) ]]; then
        priv usermod --del-subuids "$SUB_RANGE" --del-subgids "$SUB_RANGE" "$ACCOUNT"
    fi
    if [[ -n $(ledger_get account) ]]; then
        priv userdel "$ACCOUNT"
        if ! rehearsal && getent group "$ACCOUNT" >/dev/null; then groupdel "$ACCOUNT"; fi
    fi
    if ! rehearsal; then
        [[ $(sha256sum </etc/subuid | cut -d' ' -f1) == "$(ledger_get pre-subuid)" ]] \
            || die "/etc/subuid differs from its pre-provisioning content; ledger kept for review"
        [[ $(sha256sum </etc/subgid | cut -d' ' -f1) == "$(ledger_get pre-subgid)" ]] \
            || die "/etc/subgid differs from its pre-provisioning content; ledger kept for review"
    fi
    if find "$LEDGER_DIR" -maxdepth 1 -name 'qualify-*.log' -print | grep -q .; then
        say "removing qualification logs with the ledger (copy them first if still needed)"
    fi
    rm -rf -- "$LEDGER_DIR"
    step_rollback_verify
}

step_rollback_verify() {
    require_identity
    [[ ! -e $OPT ]] || die "$OPT remains"
    [[ ! -e $LEDGER_DIR ]] || die "$LEDGER_DIR remains"
    if rehearsal; then
        say "rollback-verify passed (rehearsal: file resources removed; account operations logged)"
        return
    fi
    if getent passwd "$ACCOUNT" >/dev/null; then die "account $ACCOUNT remains"; fi
    if getent group "$ACCOUNT" >/dev/null; then die "group $ACCOUNT remains"; fi
    [[ ! -e $HOME_DIR ]] || die "$HOME_DIR remains"
    [[ ! -e /var/lib/systemd/linger/$ACCOUNT ]] || die "linger entry remains"
    local f
    for f in /etc/subuid /etc/subgid; do
        [[ -z $(subid_lines "$f") ]] || die "$f still allocates $SUB_RANGE or names $ACCOUNT"
    done
    if ps -eo uid= | awk -v w="$WORKLOAD_ID" '$1 == w' | grep -q .; then die "workload ID processes remain"; fi
    if find /opt /var/lib /var/tmp /tmp -xdev -uid "$WORKLOAD_ID" -print -quit 2>/dev/null | grep -q .; then
        die "files owned by workload ID $WORKLOAD_ID remain"
    fi
    say "rollback-verify passed: no resource of this procedure remains"
}

STEP=${1:-}
shift || true
case $STEP in
    preflight) step_preflight ;;
    provision) step_provision ;;
    deploy) step_deploy "$@" ;;
    verify) step_verify ;;
    qualify) step_qualify "$@" ;;
    rollback) step_rollback ;;
    rollback-verify) step_rollback_verify ;;
    *) sed -n '2,16p' "$0"; exit 2 ;;
esac
