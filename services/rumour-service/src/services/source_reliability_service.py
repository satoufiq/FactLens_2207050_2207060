from typing import Any, Dict, List

from rapidfuzz import fuzz


class SourceReliabilityService:
    """
    Finds syndicated copies, so one wire story is not counted several times.
    The reliability score itself comes from utils/source_registry.py.
    """

    def cluster_and_deduplicate(self, evidence_items: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Detects syndicated or copied articles across news outlets.
        Articles with title/lead text similarity > 85% are clustered as a single news wire.
        """
        if not evidence_items:
            return {
                "clusters": [],
                "independent_sources_count": 0,
                "items": []
            }

        clusters: List[List[int]] = []

        for i, item_a in enumerate(evidence_items):
            text_a = (item_a.get("title", "") + " " + item_a.get("snippet", "")[:120]).strip()
            assigned = False

            for cluster in clusters:
                rep_idx = cluster[0]
                item_b = evidence_items[rep_idx]
                text_b = (item_b.get("title", "") + " " + item_b.get("snippet", "")[:120]).strip()

                sim = fuzz.token_set_ratio(text_a, text_b)
                if sim >= 85:
                    cluster.append(i)
                    assigned = True
                    break

            if not assigned:
                clusters.append([i])

        # Mark duplicates
        enriched_items = []
        for i, item in enumerate(evidence_items):
            # Find its cluster
            cluster_id = next((cid for cid, c in enumerate(clusters) if i in c), 0)
            is_primary_in_cluster = (clusters[cluster_id][0] == i)
            copy = dict(item)
            copy["cluster_id"] = cluster_id
            copy["is_syndicated_copy"] = not is_primary_in_cluster
            enriched_items.append(copy)

        return {
            "clusters": clusters,
            "independent_sources_count": len(clusters),
            "items": enriched_items
        }

