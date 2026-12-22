"""Shared data contract for TapJury (owned by TJLead).

Only TJLead edits this package. Every module (core, web, report, device, cli)
reads and writes the structures defined here, following docs/contracts.md.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

SCHEMA_VERSION = 1
LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
# User ids, case ids and evidence checkpoint ids become path segments / JSON
# keys; reject traversal and separators (docs/contracts.md section 15.2).
IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def is_safe_identifier(value: Any) -> bool:
    return (
        isinstance(value, str)
        and bool(IDENTIFIER_RE.fullmatch(value))
        and ".." not in value
    )


class PlanError(ValueError):
    """Invalid plan or configuration (CLI exit code 3)."""


class Result(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    BLOCKED = "BLOCKED"
    NOT_RUN = "NOT_RUN"


class Scope(str, Enum):
    MUST = "must"
    EXPLORE = "explore"


class Platform(str, Enum):
    WEB = "web"
    DESKTOP = "desktop"
    ANDROID = "android"
    IOS = "ios"


class Priority(str, Enum):
    P0 = "P0"
    P1 = "P1"
    P2 = "P2"


class IssueCategory(str, Enum):
    DATA_LOSS = "data_loss"
    FUNCTIONAL = "functional"
    UX = "ux"


PRIORITY_BY_CATEGORY: dict[str, str] = {
    IssueCategory.DATA_LOSS.value: Priority.P0.value,
    IssueCategory.FUNCTIONAL.value: Priority.P1.value,
    IssueCategory.UX.value: Priority.P2.value,
}

SEED_SCHEMES = ("none", "url-query-b64json")


def _is_text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _str_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value]


def _raw_list(value: Any) -> list[Any]:
    """Keep raw item types so validation can reject non-strings (not coerce)."""
    return list(value) if isinstance(value, list) else []


@dataclass
class Target:
    """The product under test. `version` is an opaque label (A/B/C): it must
    never describe defect nature, because operators must not learn it."""

    name: str
    entry: str
    version: str
    platform: str = Platform.WEB.value
    environment: str = "local"
    seed_scheme: str = "none"
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "entry": self.entry,
            "version": self.version,
            "platform": self.platform,
            "environment": self.environment,
            "seed_scheme": self.seed_scheme,
            "notes": self.notes,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Target:
        return cls(
            name=str(data.get("name", "")),
            entry=str(data.get("entry", "")),
            version=str(data.get("version", "")),
            platform=str(data.get("platform", Platform.WEB.value)),
            environment=str(data.get("environment", "local")),
            seed_scheme=str(data.get("seed_scheme", "none")),
            notes=str(data.get("notes", "")),
        )


@dataclass
class EvidenceCheckpoint:
    """A visible moment the judge must cite from real observations."""

    id: str
    when: str

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "when": self.when}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> EvidenceCheckpoint:
        return cls(id=str(data.get("id", "")), when=str(data.get("when", "")))


@dataclass
class Acceptance:
    """Judge-only criteria. Never shown to the operating AI user."""

    pass_when: str
    fail_when: str
    blocked_when: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "pass_when": self.pass_when,
            "fail_when": self.fail_when,
            "blocked_when": self.blocked_when,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Acceptance:
        return cls(
            pass_when=str(data.get("pass_when", "")),
            fail_when=str(data.get("fail_when", "")),
            blocked_when=str(data.get("blocked_when", "")),
        )


@dataclass
class Case:
    case_id: str
    title: str
    feature: str
    priority: str
    scope: str
    user_id: str
    goal: str
    preconditions: str
    acceptance: Acceptance
    evidence_required: list[EvidenceCheckpoint] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "title": self.title,
            "feature": self.feature,
            "priority": self.priority,
            "scope": self.scope,
            "user_id": self.user_id,
            "goal": self.goal,
            "preconditions": self.preconditions,
            "acceptance": self.acceptance.to_dict(),
            "evidence_required": [item.to_dict() for item in self.evidence_required],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Case:
        return cls(
            case_id=str(data.get("case_id", "")),
            title=str(data.get("title", "")),
            feature=str(data.get("feature", "")),
            priority=str(data.get("priority", "")),
            scope=str(data.get("scope", "")),
            user_id=str(data.get("user_id", "")),
            goal=str(data.get("goal", "")),
            preconditions=str(data.get("preconditions", "")),
            acceptance=Acceptance.from_dict(data.get("acceptance") or {}),
            evidence_required=[
                EvidenceCheckpoint.from_dict(item) for item in data.get("evidence_required") or []
            ],
        )


@dataclass
class UserProfile:
    user_id: str
    name: str
    persona: str
    seed: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "user_id": self.user_id,
            "name": self.name,
            "persona": self.persona,
            "seed": self.seed,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> UserProfile:
        seed = data.get("seed")
        return cls(
            user_id=str(data.get("user_id", "")),
            name=str(data.get("name", "")),
            persona=str(data.get("persona", "")),
            seed=seed if isinstance(seed, dict) else None,
        )


@dataclass
class Safety:
    environment: str = "local"
    allow_irreversible: bool = False
    allow_remote: bool = False
    redact: list[str] = field(default_factory=list)
    # Extra patterns that extend (never replace) the built-in irreversible
    # action patterns in tapjury.shared.safety.
    extra_irreversible_patterns: list[str] = field(default_factory=list)
    # Extra origins (scheme://host[:port]) the browser executor may load in
    # addition to the entry origin; anything else is blocked (contracts-live §5).
    allowed_origins: list[str] = field(default_factory=list)
    # Public deployment mode (contracts-v3 §4): the executor must re-resolve
    # every request/redirect/WebSocket host and reject non-public IPs.
    require_public_ips: bool = False

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "environment": self.environment,
            "allow_irreversible": self.allow_irreversible,
            "allow_remote": self.allow_remote,
            "redact": list(self.redact),
        }
        if self.extra_irreversible_patterns:
            data["extra_irreversible_patterns"] = list(
                self.extra_irreversible_patterns
            )
        if self.allowed_origins:
            data["allowed_origins"] = list(self.allowed_origins)
        if self.require_public_ips:
            data["require_public_ips"] = True
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Safety:
        return cls(
            environment=str(data.get("environment", "local")),
            allow_irreversible=bool(data.get("allow_irreversible", False)),
            allow_remote=bool(data.get("allow_remote", False)),
            redact=_str_list(data.get("redact")),
            extra_irreversible_patterns=_raw_list(
                data.get("extra_irreversible_patterns")
            ),
            allowed_origins=_raw_list(data.get("allowed_origins")),
            require_public_ips=bool(data.get("require_public_ips", False)),
        )


@dataclass
class Plan:
    schema_version: int = SCHEMA_VERSION
    plan_id: str = ""
    target: Target | None = None
    users: list[UserProfile] = field(default_factory=list)
    cases: list[Case] = field(default_factory=list)
    safety: Safety = field(default_factory=Safety)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "plan_id": self.plan_id,
            "target": self.target.to_dict() if self.target else None,
            "users": [user.to_dict() for user in self.users],
            "cases": [case.to_dict() for case in self.cases],
            "safety": self.safety.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Plan:
        target = data.get("target")
        return cls(
            schema_version=int(data.get("schema_version", 0) or 0),
            plan_id=str(data.get("plan_id", "")),
            target=Target.from_dict(target) if isinstance(target, dict) else None,
            users=[UserProfile.from_dict(item) for item in data.get("users") or []],
            cases=[Case.from_dict(item) for item in data.get("cases") or []],
            safety=Safety.from_dict(data.get("safety") or {}),
        )

    @classmethod
    def from_json(cls, text: str) -> Plan:
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise PlanError(f"plan is not valid JSON: {exc}") from None
        if not isinstance(data, dict):
            raise PlanError("plan must be a JSON object")
        plan = cls.from_dict(data)
        plan.validate()
        return plan

    @classmethod
    def load(cls, path: Path | str) -> Plan:
        file_path = Path(path)
        try:
            text = file_path.read_text(encoding="utf-8")
        except OSError as exc:
            raise PlanError(f"cannot read plan {file_path}: {exc.strerror or exc}") from None
        return cls.from_json(text)

    def dump(self, path: Path | str) -> None:
        Path(path).write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    def validate(self) -> None:
        errors: list[str] = []
        if self.schema_version != SCHEMA_VERSION:
            errors.append(f"schema_version must be {SCHEMA_VERSION}")
        if not _is_text(self.plan_id):
            errors.append("plan_id is required")
        t = self.target
        if t is None:
            errors.append("target is required")
        else:
            if not _is_text(t.name):
                errors.append("target.name is required")
            if not _is_text(t.version):
                errors.append("target.version is required (opaque label such as A/B/C)")
            if t.platform not in {item.value for item in Platform}:
                errors.append(f"target.platform must be one of {[item.value for item in Platform]}")
            if t.environment != "local":
                errors.append("target.environment must be 'local'")
            if t.seed_scheme not in SEED_SCHEMES:
                errors.append(f"target.seed_scheme must be one of {list(SEED_SCHEMES)}")
            if not _is_text(t.entry):
                errors.append("target.entry is required")
            elif t.platform == Platform.WEB.value:
                parsed = urlparse(t.entry)
                if parsed.scheme not in ("http", "https") or not parsed.hostname:
                    errors.append("target.entry must be an http(s) URL for web")
                elif not self.safety.allow_remote and parsed.hostname not in LOCAL_HOSTS:
                    errors.append(
                        f"target.entry host {parsed.hostname!r} is not local; "
                        "only local test environments are allowed by default (safety.allow_remote)"
                    )
        s = self.safety
        if s.environment != "local":
            errors.append("safety.environment must be 'local'")
        if s.allow_irreversible:
            errors.append("safety.allow_irreversible is not supported; irreversible actions are forbidden")
        for index, pattern in enumerate(s.extra_irreversible_patterns):
            if not isinstance(pattern, str) or not _is_text(pattern):
                errors.append(f"safety.extra_irreversible_patterns[{index}] must be a non-empty string")
        for index, origin in enumerate(s.allowed_origins):
            problem: str | None = None
            parsed_origin = None
            if not isinstance(origin, str) or not origin.strip():
                problem = "must be an origin like http://127.0.0.1:9000"
            else:
                parsed_origin = urlparse(origin)
                try:
                    port = parsed_origin.port
                except ValueError:
                    port = None
                    problem = "has an invalid port"
                if problem is None and (
                    parsed_origin.scheme not in ("http", "https")
                    or not parsed_origin.hostname
                    or parsed_origin.path not in ("", "/")
                    or parsed_origin.query
                    or parsed_origin.fragment
                    or parsed_origin.username
                    or parsed_origin.password
                    or (port is not None and not 1 <= port <= 65535)
                ):
                    problem = "must be an origin like http://127.0.0.1:9000"
            if problem is not None:
                errors.append(f"safety.allowed_origins[{index}] {problem}")
            elif (
                parsed_origin is not None
                and parsed_origin.hostname not in LOCAL_HOSTS
                and not s.allow_remote
            ):
                errors.append(
                    f"safety.allowed_origins[{index}] host {parsed_origin.hostname!r} is not local; "
                    "set safety.allow_remote=true to authorize remote origins"
                )

        if not self.users:
            errors.append("at least one user is required")
        user_ids: set[str] = set()
        for index, user in enumerate(self.users):
            label = f"users[{index}]"
            if not _is_text(user.user_id):
                errors.append(f"{label}.user_id is required")
            elif not is_safe_identifier(user.user_id):
                errors.append(
                    f"{label}.user_id contains unsafe characters (allowed: letters, digits, . _ -, no '..', max 64)"
                )
            elif user.user_id in user_ids:
                errors.append(f"duplicate user_id: {user.user_id}")
            user_ids.add(user.user_id)
            if not _is_text(user.name):
                errors.append(f"{label}.name is required")
            if not _is_text(user.persona):
                errors.append(f"{label}.persona is required")
            if user.seed is not None and t is not None and t.seed_scheme == "none":
                errors.append(f"{label}.seed requires target.seed_scheme other than 'none'")

        if not self.cases:
            errors.append("at least one case is required")
        case_ids: set[str] = set()
        for index, case in enumerate(self.cases):
            label = f"cases[{index}]"
            if not _is_text(case.case_id):
                errors.append(f"{label}.case_id is required")
            elif not is_safe_identifier(case.case_id):
                errors.append(
                    f"{label}.case_id contains unsafe characters (allowed: letters, digits, . _ -, no '..', max 64)"
                )
            elif case.case_id in case_ids:
                errors.append(f"duplicate case_id: {case.case_id}")
            case_ids.add(case.case_id)
            for attr in ("title", "feature", "goal", "preconditions"):
                if not _is_text(getattr(case, attr)):
                    errors.append(f"{label}.{attr} is required")
            if case.priority not in {item.value for item in Priority}:
                errors.append(f"{label}.priority must be one of {[item.value for item in Priority]}")
            if case.scope not in {item.value for item in Scope}:
                errors.append(f"{label}.scope must be one of {[item.value for item in Scope]}")
            if case.user_id not in user_ids:
                errors.append(f"{label}.user_id {case.user_id!r} is not defined in users")
            for attr in ("pass_when", "fail_when", "blocked_when"):
                if not _is_text(getattr(case.acceptance, attr)):
                    errors.append(f"{label}.acceptance.{attr} is required")
            if not case.evidence_required:
                errors.append(f"{label}.evidence_required needs at least one checkpoint")
            checkpoint_ids: set[str] = set()
            for cp_index, checkpoint in enumerate(case.evidence_required):
                if not _is_text(checkpoint.id):
                    errors.append(f"{label}.evidence_required[{cp_index}].id is required")
                elif not is_safe_identifier(checkpoint.id):
                    errors.append(
                        f"{label}.evidence_required[{cp_index}].id contains unsafe characters"
                    )
                elif checkpoint.id in checkpoint_ids:
                    errors.append(f"{label}.evidence_required duplicate id: {checkpoint.id}")
                checkpoint_ids.add(checkpoint.id)
                if not _is_text(checkpoint.when):
                    errors.append(f"{label}.evidence_required[{cp_index}].when is required")

        if not any(case.scope == Scope.MUST.value for case in self.cases):
            errors.append("at least one must case is required")
        if s.require_public_ips and not s.allow_remote:
            errors.append("safety.require_public_ips requires safety.allow_remote=true")

        if errors:
            raise PlanError("; ".join(errors))

    def must_cases(self) -> list[Case]:
        return [case for case in self.cases if case.scope == Scope.MUST.value]

    def explore_cases(self) -> list[Case]:
        return [case for case in self.cases if case.scope == Scope.EXPLORE.value]

    def case(self, case_id: str) -> Case:
        for case in self.cases:
            if case.case_id == case_id:
                return case
        raise KeyError(case_id)

    def user(self, user_id: str) -> UserProfile:
        for user in self.users:
            if user.user_id == user_id:
                return user
        raise KeyError(user_id)
