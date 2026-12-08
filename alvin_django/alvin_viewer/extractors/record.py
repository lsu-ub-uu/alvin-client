from typing import List
from lxml import etree
from urllib.parse import urlparse

from django.conf import settings

from services.nodes import text, attr, element, elements, first
from services.metadata import _get_label, _get_value, _get_attribute_item, agents, dates, location
from .common import _norm_rt, _xp
from .common import *
from .records import AlvinRecord
from .metadata import Appraisal, Axis, ClassificationEntry, ClassificationsBlock, Coin, Dimension, FilesBlock, FileGroup, File, Measure, SubjectMiscBlock, SubjectMiscEntry

rt = _norm_rt("alvin-record")

def _to_external_url(url: str) -> str:
    """
    Forces external access url for fetched data

    """

    if not url:
        return url

    base_url = getattr(settings, "EXTERNAL_ACCESS_URL", "").rstrip("/")
    parsed = urlparse(url)
    
    path_and_query = parsed.path
    if parsed.query:
        path_and_query += f"?{parsed.query}"

    if base_url:
        return f"{base_url}{path_and_query}"

    return path_and_query

def extract(root: etree._Element) -> AlvinRecord:
    
    tor = decorated_list_item(root, _xp(rt, "typeOfResource"))
    component_type = "msContents/msItem01" if tor.code == "txt" else "descriptionOfSubordinateComponents/component01"

    return AlvinRecord(
        id = text(root, _xp(rt, "recordInfo/id")),
        created = decorated_text(root, _xp(rt, "recordInfo/tsCreated")),
        last_updated = decorated_text(root, _xp(rt, "recordInfo/updated/tsUpdated")),
        record_type = "alvin-record",
        type_of_resource = tor,
        collection = decorated_list_item(root, _xp(rt, "collection")),
        production_method = decorated_list_item(root, _xp(rt, "productionMethod")),
        main_title = titles(root, _xp(rt, "title")),
        variant_titles = titles(root, _xp(rt, "variantTitle")),
        agents = agents(root, _xp(rt, "agent")),
        location = location(root, _xp("record", "physicalLocation/heldBy/location")),
        sublocation = decorated_text(root, _xp(rt, "physicalLocation/sublocation")),
        shelf_mark = decorated_text(root, _xp(rt, "physicalLocation/shelfMark")),
        former_shelf_mark = decorated_texts(root, _xp(rt, "physicalLocation/formerShelfMark")),
        subcollection = decorated_list(root, _xp(rt, "physicalLocation/subcollection/*")),
        physical_location_note = decorated_text(root, _xp(rt, "physicalLocation/note[@noteType='general']"), _xp(rt, "physicalLocation")),
        languages = decorated_list(root, _xp(rt, "language")),
        description_languages = decorated_list(root, _xp(rt, "adminMetadata/descriptionLanguage")),
        extent = decorated_text(root, _xp(rt, "extent")),
        edition_statement = decorated_text(root, _xp(rt, "editionStatement")),
        origin_places = origin_places(root, _xp(rt, "originPlace")),
        publications = decorated_texts(root, _xp(rt, "publication")),
        origin_date = dates(root, _xp(rt, "originDate"), "start", "end"),
        date_other = [dates(date, ".", "start", "end") for date in elements(root, _xp(rt, "dateOther"))] or None,
        dimensions = _dimensions(root, _xp(rt, "dimensions")),
        measure = _measure(root, _xp(rt, "measure")),
        base_material = decorated_list(root, _xp(rt, "baseMaterial")),
        applied_material = decorated_list(root, _xp(rt, "appliedMaterial")),
        physical_description_notes = decorated_texts_with_type(root, _xp(rt, "physicalDescription"), "note", "physicalDescriptionNoteTypeCollection", "./@noteType"),
        summary = decorated_text(root, _xp(rt, "summary")),
        transcription = decorated_text(root, _xp(rt, "transcription")),
        table_of_contents = decorated_text(root, _xp(rt, "tableOfContents")),
        literature = decorated_text(root, _xp(rt, "listBibl")),
        notes = decorated_texts_with_type(root, _xp(rt, "note"), ".", "noteTypeCollection", "./@noteType", exclude_types={"internal"}),
        access_policy = decorated_text(root, _xp(rt, "accessPolicy")),
        related_records = related_records(root, _xp(rt, "relatedTo")),
        electronic_locators = electronic_locators(root, _xp(rt, "electronicLocator")),
        genre_form = decorated_list(root, _xp(rt, "genre")),
        subjects = _subjects_misc(root, _xp(rt, "subject[not(@type = 'person' or @type = 'organisation' or @type = 'place')]")),
        subject_person = subject_authority(root, rt, "person"),
        subject_organisation = subject_authority(root, rt, "organisation"),
        subject_place = subject_authority(root, rt, "place"),
        classifications = _classifications(root, _xp(rt, "classification")),
        deco_note = decorated_text(root, _xp(rt, "decoNote")),
        binding = decorated_text(root, _xp(rt, "bindingDesc/binding"), _xp(rt, "bindingDesc")),
        binding_deco_note = decorated_text(root, _xp(rt, "bindingDesc/decoNote"), _xp(rt, "bindingDesc")),
        identifiers = identifiers(root, _xp(rt, "identifier")),
        work = related_works(root, _xp(rt, "work")),
        files = files(root, _xp(rt, "fileSection")),
        urn_nbn = decorated_text(root, _xp(rt, "recordInfo/urn")),
        components = components(elements(root, _xp(rt, component_type))),

        # Archives
        level = decorated_list_item(root, _xp(rt, "level")),
        shelf_metres = decorated_text(root, _xp(rt, "extent[@unit='shelfMetres']")),
        archival_units = decorated_text(root, _xp(rt, "extent[@unit='archivalUnits']")),
        other_findaid = decorated_texts(root, _xp(rt, "otherfindaid")),
        weeding = decorated_texts(root, _xp(rt, "weeding")),
        related_material = decorated_texts(root, _xp(rt, "relatedmaterial")),
        arrangement = decorated_texts(root, _xp(rt, "arrangement")),
        accruals = decorated_texts(root, _xp(rt, "accruals")),

        # Manuscripts
        locus = decorated_text(root, _xp(rt, "locus")),
        incipit = decorated_text(root, _xp(rt, "incipit")),
        explicit = decorated_text(root, _xp(rt, "explicit")),
        rubric = decorated_text(root, _xp(rt, "rubric")),
        final_rubric = decorated_text(root, _xp(rt, "finalRubric")),

        # Musical notation
        music_key = decorated_list(root, _xp(rt, "musicKey")),
        music_key_other = decorated_text(root, _xp(rt, "musicKeyOther")),
        music_medium = decorated_list(root, _xp(rt, "musicMedium")),
        music_medium_other = decorated_text(root, _xp(rt, "musicMediumOther")),
        music_notation = decorated_list(root, _xp(rt, "musicNotation")),

        # Cartographic
        scale = decorated_text(root, _xp(rt, "cartographicAttributes/scale")),
        projection = decorated_text(root, _xp(rt, "cartographicAttributes/projection")),
        coordinates = decorated_text(root, _xp(rt, "cartographicAttributes/coordinates")),

        # Numismatic
        appraisal = appraisal(root, _xp(rt, "appraisal")),
        axis = axis(root, _xp(rt, "axis")),
        edge = edge(root, _xp(rt, "edge"), "edgeDescription", "legend"),
        conservation_state = decorated_list(root, _xp(rt, "conservationState")),
        obverse = coin(root, _xp(rt, "obverse")),
        reverse = coin(root, _xp(rt, "reverse")),
        countermark = decorated_texts(root, _xp(rt, "countermark"))
    )

def appraisal(root: etree._Element, xp: str) -> Appraisal:
    target = element(root, xp)
    if target is None:
        return None
    
    a = Appraisal(
        label = _get_label(target),
        value = text(target, "value"),
        currency = text(target, "currency"),
    )

    if a.is_empty():
        return None
    return a

def axis(root: etree._Element, xp: str) -> Axis:
    target = element(root, xp)
    if target is None:
        return None
    
    a = Axis(
        label = _get_label(target),
        clock = decorated_list_item(target, "clock"),
    )

    if a.is_empty():
        return None
    return a

def coin(root: etree._Element, xp: str) -> Coin:
    target = element(root, xp)
    if target is None:
        return None

    c = Coin(
        label = _get_label(target),
        description = decorated_text(target, "description"),
        legend = decorated_text(target, "legend"),
    )
    
    if all(text.is_empty() for text in [c.description, c.legend]):
        return None
    return c

def files(root: etree._Element, xp: str) -> FilesBlock | None:
    target = element(root, xp)
    if not target:
        return None
    
    files = FilesBlock(
        rights = _get_value(element(target, "./rights")),
        rights_code = text(target, "./rights"),
        rights_label = _get_label(element(target, "./rights")),
        digital_origin = _get_value(target, "./digitalOrigin"),
        file_groups = [
            FileGroup(
                type = _get_value(group, "./use"),
                type_code = text(group, "./use"),
                files = [File(
                    label = text(file, "./label"),
                    binary_type = attr(element(file, "./fileLocation/linkedRecord/binary"), "./@type"),
                    type = _get_value(file, "./fileType"),
                    binary_id = text(file, "./fileLocation/linkedRecordId"),
                    original_name = text(file, "./fileLocation/linkedRecord/binary/master/originalFileName"),
                    master_url = text(file, "./fileLocation/linkedRecord/binary/master/master/actionLinks/read/url"),
                    master_type = text(file, "./fileLocation/linkedRecord/binary/master/master/mimeType"),
                    jp2_url = text(file, "./fileLocation/linkedRecord/binary/jp2/jp2/actionLinks/read/url"),
                    thumbnail_url = _to_external_url(text(file, "./fileLocation/linkedRecord/binary/thumbnail/thumbnail/actionLinks/read/url")),
                )
                for file in elements(group, "file")],
            )
            for group in elements(target, "fileGroup")
        ]
    )
    
    if all(not f for f in files.file_groups):
        return None
    return files

def _subjects_misc(root: etree._Element, xp: str) -> SubjectMiscBlock | None:
    
    targets = elements(root, xp)
    if targets is None:
        return None

    subjects = [SubjectMiscEntry(
            label = _get_label(e),
            authority = _get_attribute_item("subjectHeadingSchemaCollection", attr(e, "./@authority")),
            topic = text(e, "topic"),
            genre_form = text(e, "genreForm"),
            geographic_coverage = text(e, "geographicCoverage"),
            temporal = text(e, "temporal"),
            occupation = text(e, "occupation"),
    ) for e in targets]

    if all(s.is_empty() for s in subjects):
        return None

    return SubjectMiscBlock(
        label = _get_label(targets[0]),
        entries = subjects
    )

def _classifications(root: etree._Element, xp) -> ClassificationsBlock | None:
    targets = elements(root, xp)
    if not targets:
        return None
    
    entries = [ClassificationEntry(
        label = _get_label(t),
        type = _get_attribute_item("classificationSchemeCollection", attr(t, "./@authority")),
        text = text(t, "."),
        ) for t in targets]

    cs = ClassificationsBlock(
        label = _get_label(element(root, xp)),
        entries = entries
    )
    
    if cs.is_empty():
        return None

    return cs

def _dimensions(root: etree._Element, xp: str) -> List[Dimension] | None:
    targets = elements(root, xp)
    if not targets:
        return None
    
    ds = [Dimension(
        label =_get_label(t),
        scope = _get_value(element(t, "scope")) or None,
        height = decorated_text(t, _xp(rt, "height", absolute=True)),
        width = decorated_text(t, _xp(rt, "width", absolute=True)),
        depth = decorated_text(t, _xp(rt, "depth", absolute=True)),
        diameter = decorated_text(t, _xp(rt, "diameter", absolute=True)),
        unit = _get_value(element(t, "unit")),
        ) for t in targets]
    
    if all(d.is_empty() for d in ds):
        return None
    return ds

def _measure(root: etree._Element, xp: str) -> Measure | None:
    target = element(root, xp)
    if target is None:
        return None
    
    m = Measure(
        label = _get_label(target),
        weight = text(target, "weight"),
        unit = _get_value(element(target, "unit"))
    )

    if m.is_empty():
        return None
    return m
