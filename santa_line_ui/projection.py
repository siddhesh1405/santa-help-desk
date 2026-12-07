"""Read Atlas-generated vectors and project them. Never modify the internal database."""

import numpy as np
from bson.binary import Binary, BinaryVectorDtype


def decode_vector(value):
    if isinstance(value, Binary):
        vector = value.as_vector()
        if vector.dtype == BinaryVectorDtype.PACKED_BIT:
            raise ValueError("Packed binary embeddings cannot be displayed by this PCA viewer")
        value = vector.data
    result = np.asarray(value, dtype=float)
    if result.ndim != 1 or not 2 <= result.size <= 8192 or not np.isfinite(result).all():
        raise ValueError("Unsupported embedding format")
    return result


def pca_points(vectors):
    """PCA of L2-normalized embeddings; normalize display axes together, not separately."""
    matrix = np.stack(vectors)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    if np.any(norms == 0):
        raise ValueError("Zero embedding")
    matrix = matrix / norms
    centered = matrix - matrix.mean(axis=0)
    # The Gram matrix keeps the decomposition small for up to 200 workshop facts.
    values, directions = np.linalg.eigh(centered @ centered.T)
    order = np.argsort(values)[::-1][:2]
    values = np.maximum(values, 0)
    coordinates = directions[:, order] * np.sqrt(values[order])
    for axis in range(2):
        anchor = np.argmax(np.abs(coordinates[:, axis]))
        if coordinates[anchor, axis] < 0:
            coordinates[:, axis] *= -1
    scale = np.max(np.abs(coordinates))
    if scale:
        coordinates /= scale
    explained = float(values[order].sum() / values.sum()) if values.sum() else 0.0
    return coordinates.tolist(), explained


async def atlas_projection(repo, phone, name, facts):
    if not hasattr(repo, "memories"):
        return {"available": False, "message": "No Atlas embeddings: this is the in-process store.", "points": []}
    indexes = await (await repo.memories.list_search_indexes(name="memories_vector")).to_list()
    if not indexes or not indexes[0].get("queryable"):
        return {"available": False, "message": "Vector index is not queryable yet.", "points": []}
    index_id = str(indexes[0]["id"])
    internal = repo._client["__mdb_internal_search"]
    names = [n for n in await internal.list_collection_names() if n.startswith(index_id + "-") or n == index_id]
    if len(names) != 1:
        return {"available": False, "message": "Generated embeddings are pending or the index is rebuilding.", "points": []}
    keys = {f.fact_key: f for f in facts}
    # Resolve source IDs from an authorized, caller-scoped query first. Never browse
    # all tenants' vectors, and never return raw embeddings to the browser.
    docs = {d["_id"]: d async for d in repo.memories.find({
        **repo._filter(phone, name), "fact_key": {"$in": list(keys)},
    }, {"fact_key": 1})}
    vectors, labels = [], []
    async for doc in internal[names[0]].find({"_id": {"$in": list(docs)}}, {"_autoEmbed.text": 1}):
        value = doc.get("_autoEmbed", {}).get("text")
        if value is None:
            continue
        vectors.append(decode_vector(value))
        labels.append(docs[doc["_id"]]["fact_key"])
    if len(vectors) < 3:
        return {"available": False, "message": f"{len(vectors)} embeddings ready; at least 3 are needed for the map.",
                "embedding_keys": labels, "points": []}
    coordinates, explained = pca_points(vectors)
    return {"available": True, "message": "2D PCA of actual Atlas embeddings (L2-normalized). Screen distances are approximate.",
            "embedding_keys": labels,
            "explained_variance": explained, "embedding_count": len(vectors),
            "points": [{"fact_key": key, "x": xy[0], "y": xy[1]} for key, xy in zip(labels, coordinates)]}
