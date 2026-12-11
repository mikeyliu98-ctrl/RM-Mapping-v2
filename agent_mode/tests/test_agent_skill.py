"""The policy-mapping-agent skill: repository copies stay in sync, the installer writes pointer skills."""
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))

import install_agents as I  # noqa: E402

REPO = I.REPO_ROOT


def test_repository_copies_match_the_template():
    expected = I.repo_skill_text()
    for rel in I.REPO_COPIES:
        path = REPO / rel / I.NAME / 'SKILL.md'
        assert path.read_text(encoding='utf-8') == expected, (
            f'{path} is out of date: regenerate it from agent_mode/agent_skill/SKILL.md')


def test_skill_is_only_a_pointer_with_required_frontmatter():
    text = I.repo_skill_text()
    assert text.startswith('---\nname: policy-mapping-agent\ndescription: ')
    assert 'agent_mode/AGENT_MODE.md' in text and '{{' not in text
    assert len(text) < 2000  # instructions live in AGENT_MODE.md, not in the skill


def test_install_and_uninstall_in_a_home_folder(tmp_path, capsys):
    assert I.main(['--home', str(tmp_path)]) == 0
    for rel in I.TARGETS.values():
        text = (tmp_path / rel / I.NAME / 'SKILL.md').read_text(encoding='utf-8')
        assert f'{REPO}/agent_mode/AGENT_MODE.md' in text
    assert I.main(['--home', str(tmp_path), '--uninstall']) == 0
    assert not any((tmp_path / rel / I.NAME).exists() for rel in I.TARGETS.values())


def test_dry_run_writes_nothing(tmp_path):
    assert I.main(['--home', str(tmp_path), '--dry-run']) == 0
    assert not any(tmp_path.iterdir())
