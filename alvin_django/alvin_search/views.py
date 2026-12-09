import json
from urllib.parse import quote
import hashlib

from django.shortcuts import render, redirect
from django.http import Http404
from django.conf import settings
from django.utils import translation
from django.core.cache import cache
from django.utils.translation import gettext_lazy as _

from services.search_navigation import fetch_search_page, save_search_navigation
from services.metadata import LocationsBlock, location, names, titles
from services.mappings import organisation, person, place 
from services.text_collector import get_item_dict
from services.alvin_api import AlvinAPI

from .metadata import SearchParams
from .query_builder import build_cora_search_url
from .extractors import extract_records_from_xml, EXTRACTOR_REGISTRY

ITEMS_DICT = get_item_dict()
api = AlvinAPI()
api_host = settings.EXTERNAL_ACCESS_URL

# Static metadata collections
COLLECTION_KEYS = {
    "resourceTypes": "typeOfResourceCollection",
    "productions": "productionMethodCollection",
    "genres": "genreCollection",
    "techniques": "appliedMaterialCollection",
    "materials": "baseMaterialCollection",
    "rights": "rightsCollection",
    "forms": "formOfWorkCollection",
    "languages": "languageCollection",
    "countries": "countryCollection",
    "historicalCountries": "historicalCountryCollection",
    "subcollections": "subcollectionCollection",
    "roles": "roleCollection",
    "genders": "genderCollection",
}


AUTHORITY_RECORD_TYPES = {
    'person': 'alvin-person',
    'organisation': 'alvin-organisation',
    'place': 'alvin-place',
    'work': 'alvin-work',
}


FILTER_PREFIXES = {
    'person': _('Person'),
    'organisation': _('Organisation'),
    'place': _('Plats'),
    'work': _('Verk'),
    'id': _('ID'),
}


STATIC_FILTER_LABELS = {
    'digital': _('Digital version'),
    'collection': _('Samlingspost'),
    'family': _('Släkt'),
}

# Maps get param to key in collection dictionary
PARAM_TO_COLLECTION = {
    'type': 'resourceTypes',
    'form': 'forms',
    'production': 'productions',
    'language': 'languages',
    'country': 'countries',
    'historical': 'historicalCountries',
    'genre': 'genres',
    'technique': 'techniques',
    'material': 'materials',
    'role': 'roles',
    'subcollection': 'subcollections',
    'right': 'rights',
    'gender': 'genders',
}


def cached_locations() -> LocationsBlock:

    cache_key = "alvin_locations"
    cached_locations = cache.get(cache_key)

    if cached_locations is not None:
        return cached_locations
        
    list_url = f'{api_host}/rest/record/alvin-location'
    xml_headers_list = {
        'Content-Type': 'application/vnd.cora.recordList+xml',
        'Accept': 'application/vnd.cora.recordList+xml',
    }

    try:
        resp = api.session.get(list_url, headers=xml_headers_list, timeout=(3, 15))
        resp.raise_for_status()
        xml_list = api._parse_xml(resp.content)

        all_locations = LocationsBlock(
            locations = [location(loc, ".", linked=False) for loc in xml_list.findall('data/record/data/location')]
        )

        cache.set(cache_key, all_locations, timeout=86400)

        return all_locations
    
    except Exception as e:
        raise Http404(f"Locations not found: {e}")


def item_collector(collection: str, lang: str) -> dict[str, str]:
    data = ITEMS_DICT.get(collection)
    if not data:
        raise Http404(f"No list found for {collection}.")

    resolved = {
        key: translations.get(lang) or translations.get("sv", key)
        for key, translations in data.items()
    }
    return dict(sorted(resolved.items(), key=lambda item: item[1].strip().casefold()))


def resolve_authority_label(key: str, record_id: str) -> str:
    record_type = AUTHORITY_RECORD_TYPES[key]
    cache_key = f"alvin_auth_label_{record_type}_{record_id}"
    
    cached_label = cache.get(cache_key)
    if cached_label:
        return cached_label

    mapping = {
        "organisation": organisation["AUTH_NAME"],
        "person": person["AUTH_NAME"],
        "place": place["AUTH_NAME"],
    }

    try:
        root = api.get_record_xml(record_type, record_id)

        label = ""
        if key in ["place", "organisation", "person"]:
            authority_names = names(root, f"data/{key}/authority", mapping[key])
            label = authority_names.title
        else:
            main_title = titles(root, f"data/{key}/title")
            label = main_title.display

        cache.set(cache_key, label, timeout=86400)
        return label
    except Exception as e:
        print(e)
        return record_id


def get_active_filters(request, locations: LocationsBlock, collections: dict) -> list:
    active_filters = []
    ignored_params = {'searchType', 'view', 'start', 'rows', 'page'}
    
    location_map = {loc.id: loc.names.title for loc in locations.locations}
    
    for key, value in request.GET.items():
        if not value or key in ignored_params or (key == 'query' and value == '**'):
            continue

        params = request.GET.copy()
        params.pop(key, None)
        remove_url = f"{request.path}?{params.urlencode()}" if params else request.path

        prefix = FILTER_PREFIXES.get(key)
        label = STATIC_FILTER_LABELS.get(key, value)

        if key == 'location':
            label = location_map.get(value, value)
        elif key in PARAM_TO_COLLECTION:
            col_dict = collections.get(PARAM_TO_COLLECTION[key], {})
            label = col_dict.get(value, value)
        elif key in AUTHORITY_RECORD_TYPES:
            label = resolve_authority_label(key, value)

        active_filters.append({
            'key': key,
            'prefix': prefix,
            'label': label,
            'remove_url': remove_url,
        })

    return active_filters


def alvin_search(request):
    
    # Clean params if empty
    if any(v == '' or (k == 'query' and v == '**') for k, v in request.GET.items()):
        cleaned = request.GET.copy()
        for k, v in list(cleaned.items()):
            if v == '' or (k == 'query' and v == '**'):
                cleaned.pop(k)
        qs = cleaned.urlencode()
        return redirect(f"{request.path}?{qs}" if qs else request.path)

    # Load params into dataclass
    search_params = SearchParams.from_querydict(request.GET)
    if search_params.searchType not in EXTRACTOR_REGISTRY:
        raise Http404("Invalid search type")

    current_lang = translation.get_language()
    if current_lang not in ('sv', 'en', 'no'):
        current_lang = 'sv'

    # Get list filters
    locations = cached_locations()
    collections = {
        key: item_collector(col_name, current_lang)
        for key, col_name in COLLECTION_KEYS.items()
    }
    
    # Pagination
    startnum = max(1, int(request.GET.get("start") or 1))
    rowsnum = min(100, max(1, int(request.GET.get("rows") or 40)))
    view = request.GET.get("view", "list")

    view_params = request.GET.copy()
    view_params.pop("view", None)
    view_params.pop("start", None)
    view_url = f"{request.path}?{view_params.urlencode()}" if view_params else request.path

    try:
        records, complete_list_size, cursor = fetch_search_page(
            api,
            api_host,
            search_params=search_params,
            start=startnum,
            rows=rowsnum,
            view=view,
            current_lang=current_lang,
        )
    except Exception as e:
        raise Http404(f"Invalid search: {e}")

    back_url = request.get_full_path()
    save_search_navigation(
        request,
        search_url=back_url,
        records=records,
        search_type=search_params.searchType,
        start=startnum,
        rows=rowsnum,
        total=complete_list_size,
    )

    context = {
        **search_params.to_context_dict(),
        **collections,
        "records": records,
        "locations": locations,
        "completeListSize": complete_list_size,
        "startnum": startnum,
        "rowsnum": rowsnum,
        "nextstartnum": startnum + rowsnum,
        "prevstartnum": startnum - rowsnum,
        "cursor": cursor,
        "encoded_link": quote(back_url, safe=""),
        "view": view,
        "view_url": view_url,
        "json_safe_str": json.dumps(search_params.query),
        "api_host": api_host,
        "external_access_url": settings.EXTERNAL_ACCESS_URL,
        "lang": request.LANGUAGE_CODE,
        "current_lang": current_lang,
        "active_filters": get_active_filters(request, locations, collections),
    }

    return render(request, "alvin_search/alvin_search.html", context)
