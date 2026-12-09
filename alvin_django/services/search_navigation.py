from __future__ import annotations

import hashlib
from dataclasses import dataclass
from urllib.parse import urlencode

from django.core.cache import cache
from django.http import HttpRequest, QueryDict
from django.utils.translation import get_language

from alvin_search.extractors import extract_records_from_xml
from alvin_search.metadata import SearchParams
from alvin_search.query_builder import build_cora_search_url

SEARCH_CACHE_VERSION = "v1"
MAX_STORED_SEARCHES = 5

SEARCH_TYPE_TO_RECORD_TYPE: dict[str, str] = {
    "alvinRecord": "alvin-record",
    "person": "alvin-person",
    "organisation": "alvin-organisation",
    "place": "alvin-place",
    "work": "alvin-work",
    "location": "alvin-location",
}


@dataclass(frozen=True)
class ViewerNavigation:
    back_url: str | None = None
    nav_data: str | None = None
    prev_id: str | None = None
    next_id: str | None = None
    current_pos: int | None = None
    total: int | None = None

    @property
    def has_stepping(self) -> bool:
        return bool(self.prev_id or self.next_id or self.current_pos is not None)


def _nav_key(search_url: str) -> str:
    digest = hashlib.md5(search_url.encode("utf-8")).hexdigest()[:12]
    return f"alvin_nav_{digest}"


def _normalized_lang() -> str:
    lang = get_language()
    return lang if lang in ("sv", "en", "no") else "sv"


def fetch_search_page(
    api,
    api_host: str,
    *,
    search_params: SearchParams,
    start: int,
    rows: int,
    view: str,
    current_lang: str | None = None,
):
    """Hämtar (records, complete_list_size, cursor) från cache eller Cora."""
    lang = current_lang or _normalized_lang()
    list_url = build_cora_search_url(api_host, search_params, start, rows, view)

    key_material = f"{lang}:{list_url}".encode("utf-8")
    cache_key = f"alvin_search_{SEARCH_CACHE_VERSION}_{hashlib.md5(key_material).hexdigest()}"

    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    headers = {
        "Content-Type": "application/vnd.cora.recordList-decorated+xml",
        "Accept": "application/vnd.cora.recordList-decorated+xml",
    }
    resp = api.session.get(list_url, headers=headers, timeout=(3, 15))
    resp.raise_for_status()
    xml_list = api._parse_xml(resp.content)

    records = extract_records_from_xml(search_params.searchType, xml_list)
    total_no = int(xml_list.findtext(".//totalNo") or 0)
    cursor = int(xml_list.findtext(".//toNo") or 0)

    result = (records, total_no, cursor)
    cache.set(cache_key, result, timeout=600)
    return result


def save_search_navigation(
    request: HttpRequest,
    *,
    search_url: str,
    records: list,
    search_type: str,
    start: int,
    rows: int,
    total: int,
) -> None:
    """Sparar aktuell söksidas ID-lista och sökparametrar i sessionen."""
    record_ids = [str(r.identifier).strip() for r in records if getattr(r, "identifier", None)]
    if not search_url or not record_ids:
        return

    key = _nav_key(search_url)
    keys = [k for k in request.session.get("alvin_nav_keys", []) if k != key]
    for old_key in keys[: max(0, len(keys) - (MAX_STORED_SEARCHES - 1))]:
        request.session.pop(old_key, None)

    request.session["alvin_nav_keys"] = keys[-(MAX_STORED_SEARCHES - 1) :] + [key]
    request.session[key] = {
        "ids": record_ids,
        "record_type": SEARCH_TYPE_TO_RECORD_TYPE.get(search_type, "alvin-record"),
        "start": start,
        "rows": rows,
        "total": total,
        "query_lists": dict(request.GET.lists()),
        "search_path": request.path,
    }


def _fetch_page_ids(api, api_host: str, *, query_lists: dict, start: int, rows: int) -> list[str]:
    qd = QueryDict("", mutable=True)
    for k, values in query_lists.items():
        qd.setlist(k, [str(v) for v in values])
    qd["start"] = str(start)
    qd["rows"] = str(rows)

    search_params = SearchParams.from_querydict(qd)
    records, _, _ = fetch_search_page(
        api,
        api_host,
        search_params=search_params,
        start=start,
        rows=rows,
        view=qd.get("view", "list"),
    )
    return [str(r.identifier).strip() for r in records]


def _build_search_url(search_path: str, query_lists: dict, start: int) -> str:
    qd = QueryDict("", mutable=True)
    for k, values in query_lists.items():
        qd.setlist(k, [str(v) for v in values])
    qd["start"] = str(start)
    qs = qd.urlencode()
    return f"{search_path}?{qs}" if qs else search_path


def resolve_viewer_navigation(
    request: HttpRequest,
    *,
    api,
    api_host: str,
    record_type: str,
    record_id: str,
    raw_data: str | None,
) -> ViewerNavigation:
    """Beräknar föregående/nästa post och position, inklusive övergångar över sidgränser."""
    if not raw_data:
        return ViewerNavigation()

    key = _nav_key(raw_data)
    ctx = request.session.get(key)
    if not ctx or ctx.get("record_type") != record_type:
        return ViewerNavigation(back_url=raw_data, nav_data=raw_data)

    record_id = str(record_id).strip()
    ids = [str(i).strip() for i in ctx["ids"]]
    start: int = ctx["start"]
    rows: int = ctx["rows"]
    total: int = ctx["total"]
    query_lists: dict = ctx["query_lists"]
    search_path: str = ctx["search_path"]

    back_url = raw_data
    nav_data = raw_data

    # Har användaren klivit över en sidgräns? Hämta intilliggande sida och uppdatera sessionen.
    if record_id not in ids:
        candidates = []
        if start + rows <= total:
            candidates.append(start + rows)
        if start > 1:
            candidates.append(max(1, start - rows))

        for candidate_start in candidates:
            try:
                page_ids = _fetch_page_ids(
                    api, api_host, query_lists=query_lists, start=candidate_start, rows=rows
                )
            except Exception:
                continue

            if record_id in page_ids:
                ids = page_ids
                start = candidate_start
                back_url = _build_search_url(search_path, query_lists, start)
                nav_data = back_url

                updated_ctx = {**ctx, "ids": ids, "start": start}
                request.session[key] = updated_ctx
                request.session[_nav_key(back_url)] = updated_ctx
                break
        else:
            return ViewerNavigation(back_url=raw_data, nav_data=raw_data)

    idx = ids.index(record_id)
    global_pos = start + idx

    prev_id: str | None = None
    if idx > 0:
        prev_id = ids[idx - 1]
    elif start > 1:
        try:
            prev_ids = _fetch_page_ids(
                api, api_host, query_lists=query_lists, start=max(1, start - rows), rows=rows
            )
            if prev_ids:
                prev_id = prev_ids[-1]
        except Exception:
            pass

    next_id: str | None = None
    if idx < len(ids) - 1:
        next_id = ids[idx + 1]
    elif global_pos < total:
        try:
            next_ids = _fetch_page_ids(
                api, api_host, query_lists=query_lists, start=start + rows, rows=rows
            )
            if next_ids:
                next_id = next_ids[0]
        except Exception:
            pass

    return ViewerNavigation(
        back_url=back_url,
        nav_data=nav_data,
        prev_id=prev_id,
        next_id=next_id,
        current_pos=global_pos,
        total=total,
    )