"""Run by test_tasks.py with Harbor's interpreter: load a generated task with Harbor's own models and print, as
one JSON line, what Harbor read from it."""

import json
import sys
from pathlib import Path

import yaml
from harbor.models.task.config import TaskConfig
from harbor.models.task.paths import TaskPaths
from harbor.models.task.verifier_mode import resolve_verifier_environment_definition

task = Path(sys.argv[1])
config = TaskConfig.model_validate_toml((task / "task.toml").read_text())
compose = yaml.safe_load((task / "environment/docker-compose.yaml").read_text())
definition = resolve_verifier_environment_definition(config, TaskPaths(task))
print(json.dumps({
    "name": config.task.name,
    "schema_version": config.schema_version,
    "agent": [config.agent.timeout_sec, config.agent.user],
    "verifier": [config.verifier.timeout_sec, config.verifier.user, config.verifier.environment_mode.value],
    "verifier_env": sorted(config.verifier.env),
    "collect": [[hook.command, hook.service, hook.timeout_sec, hook.user] for hook in config.verifier.collect],
    "verifier_definition": [definition.directory.name, definition.bundled_tests, definition.config.docker_image],
    "solution_env": sorted(config.solution.env),
    "environment_env": config.environment.env,
    "mcp": [[server.name, server.transport, server.url] for server in config.environment.mcp_servers],
    "artifacts": [[a.source, a.destination, a.service] for a in config.artifacts],
    "healthcheck": config.environment.healthcheck.command,
    "services": sorted(compose["services"]),
    "sim_environment": compose["services"]["sim"]["environment"],
    "main": compose["services"]["main"],
}))  # fmt: skip
