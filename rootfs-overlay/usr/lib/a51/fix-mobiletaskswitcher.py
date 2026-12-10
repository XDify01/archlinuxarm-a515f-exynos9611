#!/usr/bin/python3
"""Apply the exact tested Qt Quick default-parameter workaround, if present."""
from pathlib import Path

p = Path('/usr/share/kwin/effects/mobiletaskswitcher/contents/ui/TaskList.qml')
if not p.is_file():
    print('a51: TaskList.qml absent; skipping compatibility workaround')
    raise SystemExit(0)
old = 'function setTaskOffsetValue(value: int, immediately = false, taskEasing = ((taskSwitcherHelpers.notHomeScreenState || (value != 0)) && (baseTaskOffset != taskSwitcherHelpers.taskOffsetValue)) ? Easing.InOutQuart : Easing.OutQuart): void {'
replacement = [
    'function setTaskOffsetValue(value, immediately, taskEasing) {',
    '    if (immediately === undefined)',
    '        immediately = false;',
    '    if (taskEasing === undefined)',
    '        taskEasing = ((taskSwitcherHelpers.notHomeScreenState || (value != 0)) && (baseTaskOffset != taskSwitcherHelpers.taskOffsetValue)) ? Easing.InOutQuart : Easing.OutQuart;',
]
lines = p.read_text().splitlines(keepends=True)
matches = [i for i, line in enumerate(lines) if line.strip() == old]
if len(matches) != 1:
    print('a51: exact affected TaskList signature not found once; leaving package unchanged')
    raise SystemExit(0)
i = matches[0]
indent = lines[i][:len(lines[i]) - len(lines[i].lstrip())]
lines[i] = '\n'.join(indent + line for line in replacement) + '\n'
p.write_text(''.join(lines))
print('a51: applied mobile task switcher compatibility workaround')
