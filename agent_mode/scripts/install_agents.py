#!/usr/bin/env python3
"""Install the policy-mapping agent as a skill in Claude Code, Codex and Antigravity.

The skill is only a pointer: it tells the agent to read agent_mode/AGENT_MODE.md in this repository. So the
agent always follows the current files; after `git pull` (or a local edit) every tool uses the new version
without reinstalling. Rerun this only if the repository folder moves.

  python3 agent_mode/scripts/install_agents.py              install for all three tools (your user account)
  python3 agent_mode/scripts/install_agents.py --dry-run    show what would be written
  python3 agent_mode/scripts/install_agents.py --uninstall  remove the installed skills

Inside the repository itself no install is needed: .claude/skills/ (Claude Code) and .agents/skills/
(Codex and Antigravity) already hold the skill. The install makes it available in any folder you open.
"""
import argparse
import shutil
import sys
from pathlib import Path

NAME = 'map-folder'
OLD_NAMES = ('policy-mapping-agent',)  # earlier name: removed when installing
AGENT_MODE = Path(__file__).resolve().parents[1]
REPO_ROOT = AGENT_MODE.parent
TEMPLATE = AGENT_MODE / 'agent_skill' / 'SKILL.md'
# user-level skill folders read by each tool
TARGETS = {
    'Claude Code': Path('.claude/skills'),
    'Codex': Path('.agents/skills'),
    'Antigravity': Path('.gemini/config/skills'),
}
# repository-level copies (relative paths, so they work wherever the repository is cloned)
REPO_COPIES = (Path('.claude/skills'), Path('.agents/skills'))


def render(root):
    return TEMPLATE.read_text(encoding='utf-8').replace('{{REPO_ROOT}}', str(root))


def repo_skill_text():
    """The repository copies use a path relative to the repository root."""
    return render('.').replace('`./', '`').replace('Repository root: .', 'Repository root: this repository (the folder that holds AGENTS.md)')


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--home', default=str(Path.home()), help=argparse.SUPPRESS)
    p.add_argument('--dry-run', action='store_true')
    p.add_argument('--uninstall', action='store_true')
    args = p.parse_args(argv)
    home = Path(args.home)
    text = render(REPO_ROOT)
    for tool, rel in TARGETS.items():
        folder = home / rel / NAME
        if args.uninstall:
            if not folder.is_dir():
                print(f'{tool}: nothing installed at {folder}')
            elif args.dry_run:
                print(f'{tool}: would remove {folder}')
            else:
                shutil.rmtree(folder)
                print(f'{tool}: removed {folder}')
            continue
        if args.dry_run:
            print(f'{tool}: would write {folder / "SKILL.md"}')
            continue
        for old in OLD_NAMES:
            stale = home / rel / old
            if (stale / 'SKILL.md').is_file() and str(REPO_ROOT) in (stale / 'SKILL.md').read_text(encoding='utf-8'):
                shutil.rmtree(stale)
                print(f'{tool}: removed the old skill {stale}')
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'SKILL.md').write_text(text, encoding='utf-8')
        print(f'{tool}: installed {folder / "SKILL.md"}')
    if not args.uninstall and not args.dry_run:
        print(f'\nThe skill points to {REPO_ROOT}. Restart open agent sessions to pick it up. Ask for it with '
              f'"use the {NAME}" (Claude Code: /{NAME}; Codex: ${NAME}).')
    return 0


if __name__ == '__main__':
    sys.exit(main())
