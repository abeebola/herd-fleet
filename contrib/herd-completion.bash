# herd tab-completion for bash, and for zsh via bashcompinit.
#
# Install (bash) — add this line to ~/.bashrc:
#   source /path/to/herd-fleet/contrib/herd-completion.bash
#
# Install (zsh) — add these lines to ~/.zshrc (compinit first: bashcompinit's
# `complete` delegates to `compdef`, which compinit provides):
#   autoload -U +X compinit bashcompinit && compinit && bashcompinit
#   source /path/to/herd-fleet/contrib/herd-completion.bash
#
# What it completes:
#   verbs      — derived live from the CMDS keys in bin/herd (never hardcoded)
#   --kind     — muse pi claude codex
#   --model    — free text, no completion offered
#   lane names — live agents parsed from `herd status` output plus ledger lanes
#   --profile / --session — completed as plain flags (no value completion)
#
# Test hook: set HERD_COMPLETION_HERD to the herd script path to override
# PATH lookup (used by tests/test_completion.py).

# Resolve the herd script: explicit override wins, else first herd on PATH.
_herd_exe() {
    if [ -n "${HERD_COMPLETION_HERD:-}" ]; then
        printf '%s\n' "$HERD_COMPLETION_HERD"
    else
        command -v herd 2>/dev/null
    fi
}

# Verbs, parsed from the CMDS keys in bin/herd so the list cannot rot.
# Matches only `"name": cmd_fn` pairs (the CMDS table shape).
_herd_verbs() {
    local exe
    exe="$(_herd_exe)" || return 0
    [ -n "$exe" ] && [ -f "$exe" ] || return 0
    grep -o '"[A-Za-z0-9_-][A-Za-z0-9_-]*": *cmd_[A-Za-z_][A-Za-z0-9_]*' \
        "$exe" 2>/dev/null | cut -d'"' -f2
}

# Lane names: first field of each `herd status` row (ledger lanes with
# live/DEAD markers, plus strays), unioned with ledger lane keys so lanes
# still complete when the server is down. `herd status` prints a
# `ship_mode:` line, an optional `strays ...` header, and `no lanes`.
_herd_lanes() {
    local exe ledger lanes
    if command -v herd >/dev/null 2>&1; then
        exe="herd"
    elif [ -n "${HERD_COMPLETION_HERD:-}" ] && [ -x "${HERD_COMPLETION_HERD:-}" ]; then
        exe="${HERD_COMPLETION_HERD}"
    else
        exe=""
    fi
    lanes=""
    if [ -n "$exe" ]; then
        lanes="$("$exe" status 2>/dev/null | awk '
            NF == 0 { next }
            /^ship_mode:/ { next }
            /^strays/ { next }
            /^no lanes$/ { next }
            { print $1 }')"
    fi
    ledger="${HERD_PROJECT:-$PWD}/.herd/ledger.json"
    if [ -f "$ledger" ] && command -v python3 >/dev/null 2>&1; then
        lanes="$lanes
$(python3 -c 'import json,sys
try:
    print("\n".join(json.load(open(sys.argv[1]))["lanes"].keys()))
except Exception:
    pass' "$ledger" 2>/dev/null)"
    fi
    # shellcheck disable=SC2001
    echo "$lanes" | sed 's/^[[:space:]]*//;s/[[:space:]]*$//' | grep -v '^$' | sort -u
}

# Flags taking a value on the herd command line (values complete per-flag).
_herd_value_flags() {
    printf '%s\n' --kind --model --profile --session --cwd --file \
        --timeout --state --name --nudge-after --reasoning-effort --effort
}

# Flag names offered after each verb.
_herd_flags_for() {
    case "$1" in
        spawn) printf '%s\n' --kind --model --profile --cwd --worktree \
            --no-nudge --reasoning-effort --effort --timeout ;;
        ops) printf '%s\n' --kind --model --reasoning-effort --session \
            --name --timeout ;;
        send) printf '%s\n' --file --review --refocus --state ;;
        watch) printf '%s\n' --any --text --resume --timeout \
            --nudge-after --no-nudge ;;
        *) return 0 ;;
    esac
}

# Verbs whose positional args are lane names.
_herd_lane_verbs() {
    printf '%s\n' spawn send watch land close adopt set
}

_herd() {
    local cur prev verb w i takes_lanes f
    COMPREPLY=()
    cur="${COMP_WORDS[COMP_CWORD]}"
    prev=""
    if [ "$COMP_CWORD" -gt 0 ]; then
        prev="${COMP_WORDS[COMP_CWORD-1]}"
    fi

    # Complete values for flags that take them.
    case "$prev" in
        --kind)
            COMPREPLY=( $(compgen -W "muse pi claude codex" -- "$cur") )
            return 0
            ;;
        --model|--profile|--session|--cwd|--file|--timeout|--state|\
--name|--nudge-after|--reasoning-effort|--effort)
            # Free text (--model) or plain flags with no value completion.
            return 0
            ;;
    esac

    # First non-flag word is the verb, skipping value-flag pairs.
    verb=""
    i=1
    while [ "$i" -lt "$COMP_CWORD" ]; do
        w="${COMP_WORDS[$i]}"
        case "$w" in
            --kind|--model|--profile|--session|--cwd|--file|--timeout|\
--state|--name|--nudge-after|--reasoning-effort|--effort)
                i=$((i + 2)) ;;
            --*) i=$((i + 1)) ;;
            *) verb="$w"; break ;;
        esac
    done

    # No verb yet: complete verbs (derived from CMDS, never hardcoded).
    if [ -z "$verb" ]; then
        COMPREPLY=( $(compgen -W "$(_herd_verbs | sort -u | tr '\n' ' ')" -- "$cur") )
        return 0
    fi

    # A flag position: complete this verb's flag names.
    case "$cur" in
        -*)
            COMPREPLY=( $(compgen -W "$(_herd_flags_for "$verb")" -- "$cur") )
            return 0
            ;;
    esac

    # A positional for a lane-taking verb: complete lane names.
    takes_lanes=0
    for f in $(_herd_lane_verbs); do
        if [ "$f" = "$verb" ]; then
            takes_lanes=1
            break
        fi
    done
    if [ "$takes_lanes" -eq 1 ]; then
        COMPREPLY=( $(compgen -W "$(_herd_lanes | tr '\n' ' ')" -- "$cur") )
        return 0
    fi
    return 0
}

# bashcompinit provides `complete` under zsh (needs compinit too); without
# it (or without bash), sourcing stays a harmless no-op.
if command -v complete >/dev/null 2>&1; then
    complete -F _herd herd 2>/dev/null || true
fi
