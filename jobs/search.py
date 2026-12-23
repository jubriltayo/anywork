import re

from django.contrib.postgres.search import SearchQuery, SearchRank, SearchVector
from rest_framework.filters import BaseFilterBackend


class JobSearchFilter(BaseFilterBackend):
    def filter_queryset(self, request, queryset, view):
        # Keep only words, so user input can't break the raw query syntax
        terms = re.findall(r"[^\W_]+", request.query_params.get("search", ""))
        if not terms:
            return queryset

        vector = (
            SearchVector("title", weight="A", config="english")
            + SearchVector(
                "category__name", "location__city", "location__state",
                "location__country", "employer__company_name", "job_type",
                weight="B", config="english",
            )
            + SearchVector("description", weight="C", config="english")
        )
        queryset = queryset.annotate(search=vector)

        # Try all words first; if nothing matches, accept any word
        for operator in (" & ", " | "):
            query = SearchQuery(
                operator.join(f"{term}:*" for term in terms),
                search_type="raw",
                config="english",
            )
            matches = queryset.filter(search=query)
            if matches.exists():
                break

        return matches.annotate(rank=SearchRank(vector, query)).order_by("-rank", "-posted_at")
