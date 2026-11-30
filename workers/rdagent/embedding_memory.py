"""RD-Agent's embedding sidecar for coder knowledge, bound to text, model and dimension."""

from __future__ import annotations

import hashlib
import importlib
import json
import os
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from . import research_memory_store as store
else:
    # Run as a script under ``python -I`` (the memory view), the worker folder is not on sys.path.
    if not __package__:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
    store = importlib.import_module(
        f"{__package__}.research_memory_store" if __package__ else "research_memory_store"
    )

_lock = store._lock
_json = store._json


class MemoryEmbeddingError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _gateway_embeddings(inputs: str | list[str]) -> dict[str, Any]:
    """Use the run's gateway session, bypassing upstream's model-agnostic vector cache."""
    import urllib.error
    import urllib.request

    request = urllib.request.Request(
        os.environ["LM_STUDIO_API_BASE"].rstrip("/") + "/embeddings",
        data=json.dumps({"model": "alpha-embed", "input": inputs}).encode(),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + os.environ["LM_STUDIO_API_KEY"],
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            body = json.load(response)
    except urllib.error.HTTPError as error:
        body = json.loads(error.read())
        detail = body.get("error", {})
        raise MemoryEmbeddingError(
            str(detail.get("code", "gateway_error")),
            str(detail.get("message", "gateway embedding failed")),
        ) from None
    return dict(body)


def gateway_embedding(text: str) -> tuple[str, list[float]]:
    body = _gateway_embeddings(text)
    return str(body["model"]), list(body["data"][0]["embedding"])


def gateway_embedding_batch(
    texts: list[str],
) -> tuple[str, list[list[float] | MemoryEmbeddingError]]:
    body = _gateway_embeddings(texts)
    results: dict[int, list[float] | MemoryEmbeddingError] = {}
    for item in body["data"]:
        index = item["index"]
        if type(index) is not int or index in results:
            raise ValueError("invalid batch embedding indices")
        results[index] = item["embedding"]
    for error in body.get("input_errors", []):
        index = error["index"]
        if type(index) is not int or index in results:
            raise ValueError("invalid batch embedding error indices")
        results[index] = MemoryEmbeddingError(error["code"], error["message"])
    if set(results) != set(range(len(texts))):
        raise ValueError("batch embedding inputs and outputs differ")
    return str(body["model"]), [results[i] for i in range(len(texts))]


class EmbeddingMemory:
    """Per-entry sidecar, checked lazily when the coder first uses its graph.

    Sidecar vectors are bound to text, model and dimension. Unknown legacy vectors are
    re-embedded. Failed entries are removed from the active graph and returned for restoration
    after retrieval; the original persistent knowledge is retained for a later run.
    """

    def __init__(
        self,
        sidecar: Path,
        events: Path,
        model: str,
        embed: Callable[[str], tuple[str, list[float]]],
    ) -> None:
        self.sidecar, self.events, self.model, self.embed = sidecar, events, model, embed
        self.embed_many = (
            gateway_embedding_batch
            if embed is gateway_embedding and os.environ.get("ALPHA_EMBEDDING_ROUTE") == "provider"
            else None
        )
        self.dimension: int | None = None
        self.failed: dict[str, str] = {}
        self.reembedded: set[str] = set()
        try:
            data = json.loads(sidecar.read_text())
        except FileNotFoundError:
            data = {"schema": "AlphaEmbeddingMemoryV1", "entries": {}}
        if data.get("schema") != "AlphaEmbeddingMemoryV1" or not isinstance(
            data.get("entries"), dict
        ):
            raise ValueError("invalid embedding memory sidecar")
        self.entries: dict[str, Any] = data["entries"]

    def checked(self, vector: Any) -> list[float]:
        import math

        if (
            not isinstance(vector, list)
            or not vector
            or any(type(v) not in (int, float) or not math.isfinite(v) for v in vector)
        ):
            raise ValueError("invalid memory vector")
        if self.dimension is not None and len(vector) != self.dimension:
            raise ValueError("memory embedding dimension changed")
        self.dimension = len(vector)
        return list(vector)

    def vector(self, text: str) -> list[float]:
        model, vector = self.embed(text)
        if model != self.model:
            raise ValueError("gateway returned a different embedding model")
        return self.checked(vector)

    def save(self) -> None:
        self.sidecar.parent.mkdir(parents=True, exist_ok=True)
        with _lock(self.sidecar.parent):
            descriptor, name = tempfile.mkstemp(prefix=".embedding-", dir=self.sidecar.parent)
            try:
                with os.fdopen(descriptor, "w") as stream:
                    json.dump(
                        {"schema": "AlphaEmbeddingMemoryV1", "entries": self.entries},
                        stream,
                        allow_nan=False,
                    )
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(name, self.sidecar)
            finally:
                Path(name).unlink(missing_ok=True)

    def remember(self, node_id: str, node: Any) -> None:
        vector = self.checked(node.embedding)
        self.entries[node_id] = {
            "model": self.model,
            "dimension": len(vector),
            "vector": vector,
            "text_sha256": hashlib.sha256(node.content.encode()).hexdigest(),
        }

    def rebuild(self, graph: Any) -> None:
        """PDVectorBase.search reads this table, not the embeddings on graph.nodes.

        Recreate its full-node rows (including trunk=content); never copy stale chunk rows
        from an old table. Nodes without a current vector retain their text only.
        """
        rows = (
            [
                {
                    "id": node_id,
                    "label": node.label,
                    "content": node.content,
                    "trunk": node.content,
                    "embedding": self.checked(node.embedding),
                }
                for node_id, node in graph.nodes.items()
                if node.embedding is not None
            ]
            if getattr(graph, "vector_base", None) is not None
            else []
        )
        if getattr(graph, "vector_base", None) is not None:
            import pandas as pd

            graph.vector_base.vector_df = pd.DataFrame(
                rows, columns=["id", "label", "content", "trunk", "embedding"]
            )
        # A restored graph can contain new vectorless nodes as well as refused inputs
        # currently hidden from search. Reporting them must not change retry eligibility.
        left_out = dict(self.failed)
        for node_id, node in graph.nodes.items():
            if node.embedding is None:
                left_out.setdefault(
                    node_id, "empty text" if not node.content.strip() else "no current vector"
                )
        (self.events.parent / "knowledge-vectors.json").write_text(
            _json(
                {
                    "knowledge_vectors": len(rows),
                    "knowledge_vectors_reembedded": len(self.reembedded),
                    "knowledge_vectors_left_out": len(left_out),
                    "knowledge_vectors_left_out_nodes": [
                        {"id": node_id, "reason": reason}
                        for node_id, reason in sorted(left_out.items())
                    ],
                    "knowledge_vector_dimension": self.dimension,
                }
            )
            + "\n"
        )

    def restore_vectors(self, graph: Any) -> None:
        """Repair the saved graph without extra calls, even if coding failed before its dump."""
        for node_id, node in graph.nodes.items():
            cached = self.entries.get(node_id, {})
            if (
                node_id not in self.failed
                and cached.get("model") == self.model
                and cached.get("text_sha256") == hashlib.sha256(node.content.encode()).hexdigest()
            ):
                node.embedding = self.checked(cached["vector"])
            else:
                node.embedding = None
                self.failed.setdefault(
                    node_id,
                    "empty text" if not node.content.strip() else "no matching cached vector",
                )
        self.rebuild(graph)

    @staticmethod
    def left_out_reason(text: str, error: Exception) -> str:
        message = str(error).lower()
        if not text.strip():
            return "empty text"
        if any(
            term in message
            for term in ("too long", "too_long", "context_length", "exceeds context")
        ):
            return "over length"
        if getattr(error, "code", None) == "embedding_input_refused" or "refused" in message:
            return "embedding refused"
        return f"{type(error).__name__}: {error}"

    def prepare(self, graph: Any, skip: Callable[[Any, Exception], None]) -> dict[str, Any]:
        removed = {}
        pending = []
        for node_id, node in list(graph.nodes.items()):
            if node_id in self.failed:
                removed[node_id] = graph.nodes.pop(node_id)
                continue
            cached = self.entries.get(node_id, {})
            text_hash = hashlib.sha256(node.content.encode()).hexdigest()
            if cached.get("model") == self.model and cached.get("text_sha256") == text_hash:
                vector = self.checked(cached["vector"])
                if cached.get("dimension") != len(vector):
                    raise ValueError("sidecar dimension differs")
                node.embedding = vector
                continue
            pending.append((node_id, node))
        vectors: list[list[float] | Exception] | None = None
        if len(pending) > 1 and self.embed_many is not None:
            try:
                model, batch = self.embed_many([node.content for _, node in pending])
                if model != self.model:
                    raise ValueError("gateway returned a different embedding model")
                if len(batch) != len(pending):
                    raise ValueError("batch embedding count differs")
                vectors = list(batch)
            except Exception as error:
                # A failed batch fails each of its inputs through the skip policy, so a budget
                # stop still ends the run there and nothing is re-sent one input at a time.
                vectors = [error] * len(pending)
        for index, (node_id, node) in enumerate(pending):
            try:
                value = vectors[index] if vectors is not None else self.vector(node.content)
                if isinstance(value, Exception):
                    raise value
                vector = self.checked(value)
            except Exception as error:
                skip(node, error)  # budget errors must raise SystemExit before marking a skip
                self.failed[node_id] = self.left_out_reason(node.content, error)
                removed[node_id] = graph.nodes.pop(node_id)
                # No stale vector can be reached by a retained neighbour reference either.
                node.embedding = None
                continue
            node.embedding = vector
            self.remember(node_id, node)
            self.reembedded.add(node_id)
            self.save()
            with self.events.open("a") as stream:
                stream.write(
                    _json(
                        {
                            "node_id": node_id,
                            "model": self.model,
                            "dimension": len(vector),
                            "text_sha256": hashlib.sha256(node.content.encode()).hexdigest(),
                        }
                    )
                    + "\n"
                )
        self.rebuild(graph)
        return removed
