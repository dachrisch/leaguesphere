"""Regression guards for the media volume permission fix.

Production failed with HTTP 500 on club logo upload because the ``media``
Docker named volume was mounted at ``/app/league_manager/media`` as
``root:root`` while the backend image runs as non-root ``django`` (uid 1000).
Three guards are required:

* the runtime backend image must create the media directory owned by
  ``django`` before dropping privileges, so Docker's empty-volume copy-up
  initialises fresh volumes with the right owner;
* the frontend (nginx) image mounts the same volume read-only at ``/media``;
  its mount directory must also be owned by uid 1000, otherwise starting the
  www container re-initialises an empty volume back to ``root:root``;
* the Ansible deploy roles must repair existing root-owned named volumes by
  chowning them from a one-off root helper container, *after* compose starts
  (so the www container cannot undo it), and leave a sentinel file so the
  volume is no longer considered empty and cannot be re-initialised by any
  container start.

These tests pin those guards and their ordering without needing Docker or a
live host.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
DOCKERFILE = ROOT / "container" / "app.Dockerfile"
NGINX_DOCKERFILE = ROOT / "container" / "nginx.Dockerfile"
LS_APP_DEPLOY = (
    ROOT / "container" / "ansible" / "roles" / "ls_app" / "tasks" / "deploy.yaml"
)
LS_DEMO_DEPLOY = (
    ROOT / "container" / "ansible" / "roles" / "ls_demo" / "tasks" / "deploy.yaml"
)


def _runtime_stage(dockerfile: Path) -> str:
    text = dockerfile.read_text()
    match = re.search(r"^FROM .+ AS app$\n(.*)", text, re.MULTILINE | re.DOTALL)
    assert match, "app.Dockerfile has no runtime `AS app` stage"
    return match.group(1)


def _shell_task(tasks: list[dict]) -> tuple[int, dict, str]:
    for index, task in enumerate(tasks):
        for module in ("ansible.builtin.shell", "shell"):
            if module not in task:
                continue
            cmd = task[module]
            if isinstance(cmd, dict):
                cmd = cmd.get("cmd", "")
            if "chown -R django:django /media" in cmd:
                return index, task, cmd
    raise AssertionError("no media-volume ownership repair task found")


def test_image_creates_owned_media_dir_before_switching_user():
    stage = _runtime_stage(DOCKERFILE)
    create = re.search(r"mkdir -p \$\{APP_DIR\}/league_manager/media", stage)
    chown = re.search(
        r"chown \$\{APP_USER\}:\$\{APP_USER\} \$\{APP_DIR\}/league_manager/media",
        stage,
    )
    drop = re.search(r"^USER \$\{APP_USER\}$", stage, re.MULTILINE)

    assert create, "runtime image must create the media directory"
    assert chown, "runtime image must own the media directory as APP_USER"
    assert drop, "runtime image must still drop to APP_USER"
    assert create.start() < drop.start()
    assert chown.start() < drop.start()


def test_frontend_image_owns_media_mount_dir():
    text = NGINX_DOCKERFILE.read_text()
    assert "FROM nginx:stable" in text
    nginx_stage = text.split("FROM nginx:stable", 1)[1]
    assert "RUN mkdir -p /media && chown 1000:1000 /media" in nginx_stage, (
        "frontend image must own /media as uid 1000 so the www container "
        "does not re-initialise an empty media volume as root:root"
    )


def test_ls_app_repairs_media_volume_after_starting_containers():
    tasks = yaml.safe_load(LS_APP_DEPLOY.read_text())
    repair_index, repair, cmd = _shell_task(tasks)
    start_index = next(
        index
        for index, task in enumerate(tasks)
        if task.get("community.docker.docker_compose_v2", {}).get("state") == "present"
    )

    assert start_index < repair_index
    assert "docker volume inspect" in cmd
    assert 'volume="{{ app.name }}_media"' in cmd
    assert "--user 0:0" in cmd
    assert '--volume "$volume:/media"' in cmd
    assert "leaguesphere/backend:staging" in cmd
    assert "leaguesphere/backend:latest" in cmd
    assert ".volume-initialized" in cmd
    assert ": > /media/.volume-initialized" in cmd
    assert "chown django:django /media/.volume-initialized" in cmd
    assert "ls.app.deploy.media" in repair.get("tags", [])
    assert repair["changed_when"] == "'repaired' in ls_media_repair.stdout"


def test_ls_demo_repairs_media_volume_after_starting_containers():
    tasks = yaml.safe_load(LS_DEMO_DEPLOY.read_text())
    repair_index, repair, cmd = _shell_task(tasks)
    pull_index = next(
        index
        for index, task in enumerate(tasks)
        if "community.docker.docker_image" in task
    )
    compose_index = next(
        index
        for index, task in enumerate(tasks)
        if "community.docker.docker_compose_v2" in task
    )

    assert pull_index < compose_index < repair_index
    assert "docker volume inspect" in cmd
    assert 'volume="{{ demo_config.app_name }}_media"' in cmd
    assert "--user 0:0" in cmd
    assert '--volume "$volume:/media"' in cmd
    assert "leaguesphere/backend:demo" in cmd
    assert ".volume-initialized" in cmd
    assert ": > /media/.volume-initialized" in cmd
    assert "chown django:django /media/.volume-initialized" in cmd
    assert "ls.demo.deploy.media" in repair.get("tags", [])
    assert repair["changed_when"] == "'repaired' in ls_demo_media_repair.stdout"


def _run_with_fake_docker(tmp_path, cmd, volume_exists, needs_chown):
    tmp_path.mkdir(parents=True, exist_ok=True)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    docker = bin_dir / "docker"
    docker.write_text("""#!/bin/sh
printf '%s\\n' "$*" >> "$DOCKER_CALLS"
if [ "$1" = "volume" ] && [ "$2" = "inspect" ]; then
  [ "$VOLUME_EXISTS" = "1" ] && exit 0 || exit 1
fi
if [ "$1" = "run" ]; then
  [ "$NEEDS_CHOWN" = "1" ] && echo repaired || echo unchanged
fi
""")
    docker.chmod(0o755)
    calls = tmp_path / "calls.log"
    result = subprocess.run(
        ["sh", "-c", cmd],
        env={
            **os.environ,
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "DOCKER_CALLS": str(calls),
            "VOLUME_EXISTS": str(int(volume_exists)),
            "NEEDS_CHOWN": str(int(needs_chown)),
        },
        capture_output=True,
        text=True,
    )
    log = calls.read_text() if calls.exists() else ""
    return result, log


@pytest.mark.parametrize(
    "deploy_file, replacements, volume, image",
    [
        (
            LS_APP_DEPLOY,
            {
                "{{ app.name }}": "leaguesphere",
                "{{ 'leaguesphere/backend:staging' if app.name == 'leaguesphere_stage' else 'leaguesphere/backend:latest' }}": "leaguesphere/backend:latest",
            },
            "leaguesphere_media",
            "leaguesphere/backend:latest",
        ),
        (
            LS_DEMO_DEPLOY,
            {"{{ demo_config.app_name }}": "leaguesphere-demo"},
            "leaguesphere-demo_media",
            "leaguesphere/backend:demo",
        ),
    ],
)
def test_repair_shell_skips_missing_volume_and_chowns_existing(
    tmp_path, deploy_file, replacements, volume, image
):
    tasks = yaml.safe_load(deploy_file.read_text())
    _, _, cmd = _shell_task(tasks)
    for placeholder, value in replacements.items():
        cmd = cmd.replace(placeholder, value)

    missing, missing_log = _run_with_fake_docker(
        tmp_path / "missing", cmd, volume_exists=False, needs_chown=False
    )
    assert missing.returncode == 0, missing.stderr
    assert missing.stdout == ""
    assert missing_log.strip() == f"volume inspect {volume}"

    repaired_dir = tmp_path / "repaired"
    repaired_dir.mkdir()
    repaired, repaired_log = _run_with_fake_docker(
        repaired_dir, cmd, volume_exists=True, needs_chown=True
    )
    assert repaired.returncode == 0, repaired.stderr
    assert repaired.stdout.strip() == "repaired"
    assert f"run --rm --user 0:0 --volume {volume}:/media" in repaired_log
    assert f"--entrypoint sh {image} -c" in repaired_log
    assert "chown -R django:django /media" in repaired_log
    assert ".volume-initialized" in repaired_log

    unchanged_dir = tmp_path / "unchanged"
    unchanged_dir.mkdir()
    unchanged, _ = _run_with_fake_docker(
        unchanged_dir, cmd, volume_exists=True, needs_chown=False
    )
    assert unchanged.returncode == 0, unchanged.stderr
    assert unchanged.stdout.strip() == "unchanged"
