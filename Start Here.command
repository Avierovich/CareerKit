#!/bin/bash
# Finder opens this file in Terminal. Keep the result visible on double-click.
finish() {
    if [[ -t 0 ]]; then
        IFS= read -r -p "Press Return to close..." _
    fi
    exit "$1"
}

unset CDPATH
if ! cd -P -- "$(/usr/bin/dirname "$0")" ||
        [[ ! -f careerkit/setup.py || ! -f careerkit/__init__.py ]]; then
    echo 'Extract the entire CareerKit ZIP, then open Start Here.command inside it.'
    finish 2
fi

# Finder may not inherit the PATH used by a Homebrew or python.org install.
for python in "$(type -P python3)" /opt/homebrew/bin/python3 /usr/local/bin/python3 \
        /Library/Frameworks/Python.framework/Versions/Current/bin/python3 \
        /Library/Frameworks/Python.framework/Versions/3.*/bin/python3; do
    [[ "$python" == /* && "$python" != "$PWD/"* && -x "$python" ]] || continue
    # Avoid triggering Apple's developer tools installer for the system stub.
    if [[ "$python" == /usr/bin/python3 ]] && ! /usr/bin/xcode-select -p >/dev/null 2>&1; then
        continue
    fi
    if "$python" -B -I -c 'import sys; sys.exit(sys.version_info < (3, 11))' >/dev/null 2>&1; then
        "$python" -B -E -s -X utf8 -m careerkit.setup
        finish "$?"
    fi
done

echo 'CareerKit needs Python 3.11 or newer. Install it from:'
echo 'https://www.python.org/downloads/macos/'
echo 'Then open Start Here.command again.'
finish 2
