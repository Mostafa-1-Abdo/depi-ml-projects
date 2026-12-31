"""Integrity-protected, client-held dispatch snapshots.

The opaque recovery token contains only this user's operational simulation
state and response. A signing key, not delivery records, may persist on the
existing private service volume. Live-provider edge weights are deliberately
not included: after recovery new replans must obtain fresh traffic or use
explicit static estimates. This is a pilot, not a production authentication
or multi-device synchronization service.
"""
from __future__ import annotations

import base64
import hmac
import json
import os
import secrets
import zlib
from dataclasses import asdict
from pathlib import Path
from time import time

from src.localization.schema import RouteManifest, Stop

MAX_TOKEN = 400_000  # below hosted POST size limit
MAX_DECODED = 4 * 1024 * 1024
TOKEN_TTL = 72 * 3600


class CheckpointCodec:
    def __init__(self, path: Path | None = None, *, clock=time):
        self.clock = clock
        self.key = secrets.token_bytes(32)
        self.persistent = False
        if path is None:
            return
        try:
            path = Path(path)
            # Existing runtime/volume directory only. No delivery data is written.
            try:
                with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out:
                    out.write(self.key)
                    out.flush()
                    os.fsync(out.fileno())
            except FileExistsError:
                pass
            key = path.read_bytes()
            if len(key) == 32:
                self.key, self.persistent = key, True
        except OSError:
            # Keep in-process recovery available if the disk is missing or read-only.
            pass

    @staticmethod
    def _state(state):
        # asdict includes only the dataclasses/operational fields required to
        # reconstruct the checkpoint. Never serialize provider edge multipliers.
        return {**state, "manifest": state["manifest"].to_dict(),
                "orders": {sid: {**order, "stop": asdict(order["stop"])}
                           for sid, order in state["orders"].items()},
                "traffic": ({"source": "static"} if state["traffic"]["source"] == "tomtom"
                            else state["traffic"])}

    def issue(self, sid, item):
        payload = {"v": 1, "expires": round(self.clock()) + TOKEN_TTL,
                   "sid": sid, "state": self._state(item["state"]),
                   "result": item["result"], "auto_live": item["auto_live"]}
        raw = json.dumps(payload, separators=(",", ":"), allow_nan=False).encode()
        if len(raw) > MAX_DECODED:
            return None
        compressed = zlib.compress(raw, level=3)
        signature = hmac.digest(self.key, compressed, "sha256")
        encoded = base64.urlsafe_b64encode(signature + compressed).decode("ascii")
        return encoded if len(encoded) <= MAX_TOKEN else None

    def restore(self, token):
        if not isinstance(token, str) or not 48 <= len(token) <= MAX_TOKEN:
            raise ValueError("Invalid recovery checkpoint.")
        try:
            signed = base64.b64decode(token.encode("ascii"), altchars=b"-_", validate=True)
            signature, compressed = signed[:32], signed[32:]
            if not hmac.compare_digest(signature, hmac.digest(self.key, compressed, "sha256")):
                raise ValueError("Invalid or unavailable recovery checkpoint.")
            inflater = zlib.decompressobj()
            raw = inflater.decompress(compressed, MAX_DECODED + 1)
            if len(raw) > MAX_DECODED or not inflater.eof or inflater.unused_data:
                raise ValueError("Invalid recovery checkpoint size.")
            payload = json.loads(raw)
            if payload["v"] != 1 or payload["expires"] < self.clock():
                raise ValueError("Recovery checkpoint expired. Export your offline progress.")
            state = payload["state"]
            state["manifest"] = RouteManifest.from_dict(state["manifest"])
            for order in state["orders"].values():
                order["stop"] = Stop.from_dict(order["stop"])
            if state["revision"] != payload["result"]["revision"]:
                raise ValueError("Invalid recovery revision.")
            return payload
        except (UnicodeError, KeyError, TypeError, json.JSONDecodeError, zlib.error) as exc:
            raise ValueError("Invalid recovery checkpoint.") from exc
