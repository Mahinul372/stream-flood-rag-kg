#!/usr/bin/env python3
"""Build the River Severn (England) corpus, graph seed, and RAG benchmark.

Sources are official only: Environment Agency (EA) datasets and the EA
real-time flood-monitoring API, GOV.UK EA / Flood Forecasting Centre
publications, and Met Office storm reports.  Every URL below was
discovered via web search / the dataset landing pages on 2026-12-20 and
checked with a bounded request (first 64 KiB; SHA-256 of that sample is
recorded).  Station and flood-area facts are a snapshot of EA API
responses retrieved the same day (OGL v3.0).

Rights policy: metadata, URLs, hashes, and short snippets only.  No
full text is redistributed by default, even where the Open Government
Licence would permit reuse with attribution; each manifest record
carries its own ``rights`` field.  Snippets are short paraphrases of
official summaries (with brief quoted phrases where marked), written
for retrieval, not reproductions of the documents.  The Historic Flood
Warnings ZIP was downloaded once to /tmp on 2026-12-20 to compute the
derived aggregates embedded below (OGL v3.0, EA attribution in
``corpus/historic_flood_warnings_aggregates.json``); the ZIP, ODS and
raw warning rows are not redistributed here.

Usage:
    python3 scripts/build_corpus.py            # offline, deterministic
    python3 scripts/build_corpus.py --fetch    # + bounded live checks

``--fetch`` re-checks document URLs (bounded range requests) and the EA
API station/flood-area records, writing ``corpus/fetch_report.json``.
It never downloads the Historic Flood Warnings ZIP or full PDFs.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT_DATE = "2026-12-20"
EA_API = "https://environment.data.gov.uk/flood-monitoring"
EA_ATTRIBUTION = (
    "This uses Environment Agency flood and river level data from the "
    "real-time data API (Beta), licensed under the Open Government "
    "Licence v3.0."
)
OGL_URL = "https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/"

# --------------------------------------------------------------------------
# Official documents.  ``sample_sha256`` is the SHA-256 of the first
# 64 KiB fetched 2026-12-20 (bounded range request), not of the full file.
# --------------------------------------------------------------------------
DOCUMENTS = [
    {
        "id": "ea-historic-flood-warnings",
        "title": "Historic Flood Warnings",
        "publisher": "Environment Agency",
        "kind": "dataset",
        "url": "https://www.data.gov.uk/dataset/d4fb2591-f4dd-4e7f-9aaf-49af94437b36/historic-flood-warnings2",
        "download_url": "https://environment.data.gov.uk/api/file/download?fileDataSetId=766cb094-b392-4bd6-a02e-f60e143f3213&fileName=Historic_Flood_Warnings.zip",
        "published": "2026-04-01",
        "updated": "2026-11-06",
        "coverage_start": "2006-01-26",
        "coverage_end": "2026-09-30",
        "coverage_note": (
            "Landing page at retrieval listed warnings issued since the flood "
            "warning system went live on 26 January 2006 to the end of "
            "September 2026 (an earlier quarterly snapshot ran to June 2026). "
            "Updated quarterly; Approval for Access product AfA435. The ZIP "
            "served by download_url on 2026-12-20 was the July 2026 edition "
            "(documentation: to end June 2026); aggregates in this corpus "
            "are for that downloaded edition only."
        ),
        "rights": "Open Government Licence (dataset metadata use constraint); attribution: Environment Agency copyright and/or database right 2026. Metadata/snippets and derived aggregates only in this corpus; the ZIP itself is not redistributed here.",
        "downloaded_edition": "July 2026 (202607 Historic Flood Warnings - EA Only.ods; documentation to end June 2026)",
        "download_retrieved": "2026-12-20",
        "download_bytes": 3628573,
        "download_sha256": "4ffd560a948b3fb2d1026d928208f2a79ba991c0f82852112f83b1bca93a0dda",
        "aggregate_file": "corpus/historic_flood_warnings_aggregates.json",
        "licence_url": OGL_URL,
        "sample_sha256": "ce1cf475f90dbdfd639d9a1e9e28e38b27e7c7a5e67ec80fb005e8113b4f5d22",
        "snippets": [
            "Historic Flood Warnings (EA product AfA435) lists Severe Flood Warnings, Flood Warnings and Flood Alerts issued since the flood warning system went live on 26 January 2006; the retrieved landing page ran to the end of September 2026 and is updated quarterly.",
            "The EA uses three flood warning codes: Severe Flood Warning means severe flooding and danger to life; Flood Warning means flooding is expected and immediate action is required; Flood Alert means flooding is possible and people should be prepared.",
            "Historic Flood Warnings covers warnings issued by the Environment Agency for flooding from rivers and the sea, and for a limited number of locations groundwater flooding; the 'warning no longer in force' value is not present in the historic data.",
            "The downloaded July 2026 Historic Flood Warnings edition (to end June 2026) has one sheet, tblAllData, with fields DATE, AREA, CODE, WARNING / ALERT AREA NAME and TYPE; it contains 85,993 message rows dated 31 January 2006 to 25 June 2026.",
            "For the 64 current EA flood areas with riverOrSea exactly River Severn, Historic Flood Warnings contains 1,368 messages for 59 codes from 27 March 2006 to 13 March 2026: 26 severe flood warning, 1,029 flood warning and 313 flood alert (including pre-2010 Flood Watch) messages, including 166 updates.",
            "Severe flood warning messages in that River Severn subset total 26 including 3 updates, clustered on 2 and 31 January 2014, February 2020 and 17 to 21 February 2022; the largest area totals are River Severn in Shropshire (191 alert messages) and River Severn in Worcestershire (122).",
            "Historic Flood Warnings rows are messages, not distinct flood events: updates, case variants of TYPE, pre-2010 Flood Watch naming and retired target-area codes all occur, so a name search for Severn gives 2,363 rows and 118 codes including estuary and Welsh reaches, unlike the 64-code current-area subset.",
        ],
    },
    {
        "id": "ea-recorded-flood-outlines",
        "title": "Recorded Flood Outlines",
        "publisher": "Environment Agency",
        "kind": "dataset",
        "url": "https://data.gov.uk/dataset/recorded-flood-outlines1",
        "published": None,
        "updated": "2025",
        "coverage_start": "1946",
        "coverage_end": None,
        "coverage_note": "Records began in 1946; limited details may be held for earlier incidents. GIS layer, updated quarterly.",
        "rights": "Open Government Licence (dataset metadata use constraint); attribution: Environment Agency copyright and/or database right 2025. Metadata only in this corpus; no geometries redistributed.",
        "licence_url": OGL_URL,
        "sample_sha256": "4a73fc3e22a1d8b3ff958cf68a84083cffcaf5fe158a833e5d4d66f2ae740b6a",
        "snippets": [
            "Recorded Flood Outlines is an EA GIS layer showing records of historic flooding from rivers, the sea, groundwater and surface water; each outline carries a consistent set of information about the recorded flood.",
            "Recorded Flood Outlines records began in 1946 when predecessor bodies started collecting detailed flooding information; absence of an outline does not mean an area has never flooded.",
            "Recorded Flood Outlines take account of defences and structures present at the time, including overtopping, breaches or blockages, and do not necessarily mean properties were flooded internally.",
        ],
    },
    {
        "id": "ea-recorded-flood-outlines-guidance",
        "title": "Recorded Flood Outlines dataset documentation (August 2025)",
        "publisher": "Environment Agency",
        "kind": "dataset_documentation",
        "url": "https://environment.data.gov.uk/file-management-open/data-sets/ed73f2e8-a3c2-44db-952d-6e359c7c3987/files/Guidance_Recorded_Flood_Outline_v6_2.pdf",
        "published": "2025-08",
        "updated": "2025-08",
        "coverage_start": None,
        "coverage_end": None,
        "coverage_note": "Guidance v6.2; planned quarterly publication dates listed include 7 August 2025, 6 November 2025 and 5 February 2026.",
        "rights": "EA dataset documentation; no explicit reuse licence stated in the sampled pages. Metadata and short paraphrase only; full text not redistributed.",
        "licence_url": None,
        "sample_sha256": "76aa56d504ca388b02387296b22d08b65b7a978465ad6dbc61863986d101c457",
        "snippets": [
            "The August 2025 Recorded Flood Outlines guidance says the dataset shows verified records of historic flooding, with data-quality flags introduced in April 2020 that may be missing for earlier outlines.",
            "Recorded Flood Outlines fields include REC_OUT_ID, REC_GRP_ID, NAME, START_DATE, END_DATE, FLOOD_SRC and FLOOD_CAUS; the guidance example outline name is 'October 2000 Floods on the Severn at Shrewsbury'.",
            "The EA aims to update Recorded Flood Outlines after a flood, but gathering and verifying data often takes months; the whole dataset is released quarterly.",
        ],
    },
    {
        "id": "ea-flood-monitoring-api-catalogue",
        "title": "Flood-monitoring API (API Catalogue entry)",
        "publisher": "Environment Agency",
        "kind": "api_documentation",
        "url": "https://www.api.gov.uk/ea/flood-monitoring/",
        "published": None,
        "updated": "2026-12-16",
        "coverage_start": None,
        "coverage_end": None,
        "coverage_note": "Near-real-time API; water levels and flows usually monitored every 15 minutes.",
        "rights": "Open Government Licence, no registration required; required attribution recorded in corpus README. Metadata/snippets only.",
        "licence_url": OGL_URL,
        "sample_sha256": "40874af7d983dfb0b35f766c7035bfef6530de2bcab0e6fb7b947ab88df756b1",
        "snippets": [
            "The EA flood-monitoring API provides near real-time flood warnings and alerts, the flood areas they apply to, water level and flow measurements, and monitoring station information.",
            "EA flood-monitoring API data is open data under the Open Government Licence with no registration; water levels and flows are usually monitored every 15 minutes, with transfer frequency rising at heightened flood risk.",
        ],
    },
    {
        "id": "ea-flood-monitoring-api-reference",
        "title": "Environment Agency Real Time flood-monitoring API reference",
        "publisher": "Environment Agency",
        "kind": "api_documentation",
        "url": "https://environment.data.gov.uk/flood-monitoring/doc/reference",
        "published": None,
        "updated": "2026-12-20",
        "coverage_start": None,
        "coverage_end": None,
        "coverage_note": "Beta service; no service-level guarantee; not for safety-critical use.",
        "rights": "Open Government Licence v3.0 as stated in the reference and API meta blocks. Metadata/snippets only.",
        "licence_url": OGL_URL,
        "sample_sha256": "4ec3b7685f0b2f0513924149cd6469b798ec60c7aef2a131a1c30af4abe1e496",
        "snippets": [
            "The EA flood-monitoring API reference lists station filters including parameter, town, catchmentName, riverName and search text in the station label, under the root https://environment.data.gov.uk/flood-monitoring.",
            "The EA flood-monitoring API is a beta service with no guarantee of service level and should not be relied on for safety-critical applications or as a replacement for official flood notification channels.",
        ],
    },
    {
        "id": "ea-severn-frmp-2021-2027",
        "title": "Severn River Basin District Flood Risk Management Plan 2021 to 2027",
        "publisher": "Environment Agency (joint plan with risk management authorities)",
        "kind": "report",
        "url": "https://assets.publishing.service.gov.uk/government/uploads/system/uploads/attachment_data/file/1118308/Severn-FRMP-2021-2027.pdf",
        "published": "2022-12",
        "updated": "2022-11-16",
        "coverage_start": "2021",
        "coverage_end": "2027",
        "coverage_note": "Second-cycle FRMP covering the part of the Severn river basin district in England.",
        "rights": "Environment Agency 2022; GOV.UK publication. No explicit OGL statement in sampled pages, so metadata and short paraphrase only; full text not redistributed.",
        "licence_url": None,
        "sample_sha256": "ef3d82e5874e00cca9a2b0542ff657e9ccaf919ba6c80c934c88b32648a674fd",
        "snippets": [
            "The Severn River Basin District Flood Risk Management Plan 2021 to 2027 (December 2022) covers the English part of the Severn basin; Natural Resources Wales produces a separate plan for Wales.",
            "The Severn FRMP 2021 to 2027 states mapping indicates 193,729 people at risk of flooding from rivers and the sea and 328,847 people at risk from surface water in the English Severn river basin district.",
            "The Severn FRMP identifies 10 Flood Risk Areas in the Severn river basin district and notes flood risk is expected to increase with climate change; main sources are fluvial, surface water and sewer flooding.",
        ],
    },
    {
        "id": "ea-severn-frmp-post-adoption",
        "title": "Severn FRMP: post-adoption statement",
        "publisher": "Environment Agency / GOV.UK",
        "kind": "report",
        "url": "https://www.gov.uk/government/publications/severn-river-basin-district-flood-risk-management-plan/severn-frmp-post-adoption-statement",
        "published": "2022-12-12",
        "updated": None,
        "coverage_start": "2021",
        "coverage_end": "2027",
        "coverage_note": "Adoption announcement for the Severn FRMP.",
        "rights": "GOV.UK content; metadata and short paraphrase only in this corpus.",
        "licence_url": None,
        "sample_sha256": "00e5664738634b8f19867940f86f2f41cff1f6ab0ea754cce6b5f07740f8267e",
        "snippets": [
            "The UK government adopted the Severn river basin district flood risk management plan on 12 December 2022; FRMPs are statutory plans under the Flood Risk Regulations 2009 covering 2021 to 2027.",
        ],
    },
    {
        "id": "ea-river-severn-cfmp-2009",
        "title": "River Severn Catchment Flood Management Plan summary report",
        "publisher": "Environment Agency",
        "kind": "report",
        "url": "https://assets.publishing.service.gov.uk/media/5a7c82dae5274a559005a5f6/River_Severn_Catchment_Management_Plan.pdf",
        "published": "2009-12",
        "updated": "2014-03-12",
        "coverage_start": None,
        "coverage_end": None,
        "coverage_note": "Summary report, version 1.1, December 2009; 50-to-100-year outlook.",
        "rights": "Environment Agency copyright; no explicit reuse licence in sampled pages. Metadata and short paraphrase only.",
        "licence_url": None,
        "sample_sha256": "ce715360d2ad0d36c31a0cf9852b502a1fc12166b0689fc90b048e3dfab2f448",
        "snippets": [
            "The River Severn Catchment Flood Management Plan summary (December 2009) estimated about 29,000 properties and 60,000 people at risk in a 1% flood event, potentially rising by up to 12% over 50 to 100 years.",
            "The River Severn CFMP sub-areas include Severn Uplands and Vyrnwy Confluence, Middle Severn Corridor, and Lower Severn Corridor and Leadon Catchment.",
        ],
    },
    {
        "id": "ffc-annual-review-2023-2024",
        "title": "Flood Forecasting Centre: annual review 2023 to 2024",
        "publisher": "Flood Forecasting Centre (Met Office and Environment Agency)",
        "kind": "report",
        "url": "https://www.gov.uk/government/publications/flood-forecasting-centre-annual-review-2023-to-2024/flood-forecasting-centre-annual-review-2023-to-2024",
        "published": "2024-10-14",
        "updated": None,
        "coverage_start": "2023-04",
        "coverage_end": "2024-03",
        "coverage_note": "Annual review of flood conditions and FFC performance.",
        "rights": "GOV.UK content; metadata and short paraphrase only in this corpus.",
        "licence_url": None,
        "sample_sha256": "d0548439f863ca06c8c34d5fb7a57d47c07f0ef51cf1ddd594937709e24924e9",
        "snippets": [
            "The Flood Forecasting Centre is a working partnership between the Met Office and the Environment Agency; its 2023 to 2024 review notes flooding affected larger slower-responding rivers such as the Severn and Trent.",
            "The FFC annual review 2023 to 2024 records Storm Henk on 2 January 2024 raising lower River Severn levels to significant impact levels, with around 2,000 properties flooded in the first week of January (EA reported).",
        ],
    },
    {
        "id": "ffc-annual-review-2024-2025",
        "title": "Flood Forecasting Centre: annual review 2024 to 2025",
        "publisher": "Flood Forecasting Centre (Met Office and Environment Agency)",
        "kind": "report",
        "url": "https://www.gov.uk/government/publications/flood-forecasting-centre-annual-review-2024-to-2025/flood-forecasting-centre-annual-review-2024-to-2025",
        "published": "2026-04-16",
        "updated": "2026-04-16",
        "coverage_start": "2024-04",
        "coverage_end": "2025-03",
        "coverage_note": "Published 16 April 2026 on GOV.UK.",
        "rights": "GOV.UK content; metadata and short paraphrase only in this corpus.",
        "licence_url": None,
        "sample_sha256": "4cdb2fa4a984169a51a1bbde944eda2be975c3dc2bc7bfa21336fbf2c4668f2f",
        "snippets": [
            "The FFC annual review 2024 to 2025 covers April 2024 to March 2025, a year with 15 named storms in total and a winter described as the second wettest in the last decade.",
            "The FFC annual review 2024 to 2025 reports the Flood Guidance Statement was issued on time 99.8% of the time against a 95% target.",
        ],
    },
    {
        "id": "ea-fcerm-report-2023-2024",
        "title": "Flood and coastal erosion risk management report: 1 April 2023 to 31 March 2024",
        "publisher": "Environment Agency",
        "kind": "report",
        "url": "https://www.gov.uk/government/publications/flood-and-coastal-risk-management-national-report/flood-and-coastal-erosion-risk-management-report-1-april-2023-to-31-march-2024",
        "published": None,
        "updated": None,
        "coverage_start": "2023-04-01",
        "coverage_end": "2024-03-31",
        "coverage_note": "National FCERM report; Severn-relevant storm sections sampled.",
        "rights": "GOV.UK content; metadata and short paraphrase only in this corpus.",
        "licence_url": None,
        "sample_sha256": "c59519d3bd00d12a00143581682bd44a99bf20ae3cfc6765b240a2ec40a8b6f1",
        "snippets": [
            "The EA flood and coastal erosion risk management report 2023 to 2024 says storms Gerrit and Henk brought record or near-record levels on rivers including the Severn, flooding around 2,500 properties nationally.",
            "The EA FCERM report 2023 to 2024 records demountable defences being deployed along the River Severn in Bewdley during the Gerrit and Henk flooding.",
        ],
    },
    {
        "id": "ea-storm-dennis-news-2020",
        "title": "Severe flood risk as England receives more than twice the average February rainfall",
        "publisher": "Environment Agency / GOV.UK",
        "kind": "news",
        "url": "https://www.gov.uk/government/news/storm-dennis-vigilance-advised-ahead-of-further-severe-weather-this-weekend",
        "published": "2020-02-14",
        "updated": "2020-02-25",
        "coverage_start": "2020-02",
        "coverage_end": "2020-02",
        "coverage_note": "Updated 25 February 2020 during Storm Dennis aftermath.",
        "rights": "GOV.UK content; metadata and short paraphrase only in this corpus.",
        "licence_url": None,
        "sample_sha256": "a2050b6ee6abf17c5454fe5e42ab51c22da1fd533086bea4aa35afe664ecdf41",
        "snippets": [
            "On 25 February 2020 the EA warned severe river flooding was expected on the River Severn, with potential overtopping of defences a high concern in Ironbridge and Bewdley after record-breaking levels.",
            "At 12:30 on 25 February 2020 there were two severe flood warnings for Ironbridge and Shrewsbury, 106 flood warnings and 155 flood alerts across the country, according to the EA.",
            "The EA named Shrewsbury, Bewdley, Bridgnorth and Ironbridge as Severn communities that should be ready for potentially severe flooding in February 2020.",
        ],
    },
    {
        "id": "ea-flood-asset-repairs-2020",
        "title": "Flood asset repairs continue during the coronavirus pandemic",
        "publisher": "Environment Agency / GOV.UK",
        "kind": "news",
        "url": "https://www.gov.uk/government/news/flood-asset-repairs-continue-during-the-coronavirus-pandemic",
        "published": "2020",
        "updated": None,
        "coverage_start": "2020-02",
        "coverage_end": "2020-08",
        "coverage_note": "Bewdley Severnside defence repair programme after February 2020 floods.",
        "rights": "GOV.UK content; metadata and short paraphrase only in this corpus.",
        "licence_url": None,
        "sample_sha256": "e6023f2352dd25c59bc52f5b7a8fb05f4ca2d1053b727db21cd182fc4303d2ee",
        "snippets": [
            "The EA reported the River Severn at Bewdley reached 5.48 m in February 2020, compared with 5.56 m in November 2000 before the Severnside defences.",
            "Bewdley's Severnside scheme protects the town side of the river with concrete flood walls, demountable barriers and pumping stations; the 2020 repair programme covered the Severnside defences in Bewdley, Worcestershire.",
        ],
    },
    {
        "id": "metoffice-storm-henk-2024",
        "title": "Storm Henk, 2 January 2024",
        "publisher": "Met Office National Climate Information Centre",
        "kind": "report",
        "url": "https://www.metoffice.gov.uk/binaries/content/assets/metofficegovuk/pdf/weather/learn-about/uk-past-events/interesting/2024/2024_01_storm_henk_v1.pdf",
        "published": "2024-01-05",
        "updated": "2024-01-05",
        "coverage_start": "2024-01-02",
        "coverage_end": "2024-01-02",
        "coverage_note": "Storm Henk was the eighth storm of the 2023-2024 season.",
        "rights": "Met Office publication; no explicit reuse licence in sampled pages. Metadata and short paraphrase only.",
        "licence_url": None,
        "sample_sha256": "ce34b93ea5c09924fbd0493dcd16b8fb9d52429a49b030a9c58053c407d7323b",
        "snippets": [
            "Met Office Storm Henk report: Henk brought damaging winds and heavy rain to southern and central England and Wales on 2 January 2024, causing flooding problems and transport disruption.",
            "During Storm Henk almost 300 flood warnings were in place in England and hundreds of properties near the River Severn in the West Midlands were flooded, in some cases for the fourth time that winter.",
        ],
    },
    {
        "id": "metoffice-storm-dennis-2020",
        "title": "Storm Dennis 15 to 16 February 2020 (historical weather factsheet)",
        "publisher": "Met Office",
        "kind": "report",
        "url": "https://www.metoffice.gov.uk/binaries/content/assets/metofficegovuk/pdf/research/library-and-archive/library/publications/historical-weather-factsheets/stormdennis15to16february2020.pdf",
        "published": "2020-02-20",
        "updated": "2020-09-15",
        "coverage_start": "2020-02-15",
        "coverage_end": "2020-02-16",
        "coverage_note": "URL host case normalized to lowercase; content verified by bounded fetch.",
        "rights": "Met Office publication; no explicit reuse licence in sampled pages. Metadata and short paraphrase only.",
        "licence_url": None,
        "sample_sha256": "81a0cdf24a0dc485aaa2c49d633cbed649298357c6833edad0094ce7425b742f",
        "snippets": [
            "Met Office Storm Dennis factsheet: Dennis brought heavy persistent rain especially to Wales and western England on 15 to 16 February 2020, with a red rain warning for parts of south Wales.",
            "Storm Dennis flooding worst affected South Wales, Herefordshire, Worcestershire and Shropshire; the River Wye and River Severn reached their highest-ever levels and the EA issued over 600 flood warnings and alerts.",
        ],
    },
    {
        "id": "ffc-fgs-2020-02-24",
        "title": "Flood Guidance Statement 17:30, 24 February 2020",
        "publisher": "Flood Forecasting Centre (Met Office and Environment Agency)",
        "kind": "flood_guidance_statement",
        "url": "https://assets.ffc-environment-agency.fgs.metoffice.gov.uk/fgs-statements/01357-2020-02-24_1730/fgs.pdf",
        "published": "2020-02-24",
        "updated": "2020-02-24",
        "coverage_start": "2020-02-24",
        "coverage_end": "2020-02-28",
        "coverage_note": "Responder guidance; overall river flood risk HIGH.",
        "rights": "Crown, Met Office and Environment Agency 2020; responder guidance. Metadata and short paraphrase only.",
        "licence_url": None,
        "sample_sha256": "840ce3f0b3bf7bfa57286339378aa8747bbbf12f60808074286c0a911e7074af",
        "snippets": [
            "Flood Guidance Statement 24 February 2020: severe river flooding impacts were expected along the River Severn on Tuesday and Wednesday, with overtopping of defences a real concern through Shrewsbury, Ironbridge and Bewdley.",
            "The 24 February 2020 Flood Guidance Statement set overall river flood risk HIGH and expected severe flooding impacts in Shrewsbury, Ironbridge and Bewdley.",
        ],
    },
    {
        "id": "ffc-fgs-2020-02-27",
        "title": "Flood Guidance Statement 10:30, 27 February 2020",
        "publisher": "Flood Forecasting Centre (Met Office and Environment Agency)",
        "kind": "flood_guidance_statement",
        "url": "https://assets.ffc-environment-agency.fgs.metoffice.gov.uk/fgs-statements/01364-2020-02-27_1030/fgs.pdf",
        "published": "2020-02-27",
        "updated": "2020-02-27",
        "coverage_start": "2020-02-27",
        "coverage_end": "2020-03-02",
        "coverage_note": "Responder guidance; overall flood risk HIGH.",
        "rights": "Crown, Met Office and Environment Agency 2020; responder guidance. Metadata and short paraphrase only.",
        "licence_url": None,
        "sample_sha256": "c12826a0d08cc3aa7664f790af52cac41845af44e6ab7f1a1b60cbe1227f315c",
        "snippets": [
            "Flood Guidance Statement 27 February 2020: ongoing severe flooding impacts on the River Severn that day, becoming significant from Friday, with severe impacts at Ironbridge, Bewdley and Worcester.",
        ],
    },
    {
        "id": "ffc-fgs-2024-11-28",
        "title": "Flood Guidance Statement 10:30, 28 November 2024 (revision)",
        "publisher": "Flood Forecasting Centre (Met Office and Environment Agency)",
        "kind": "flood_guidance_statement",
        "url": "https://assets.ffc-environment-agency.fgs.metoffice.gov.uk/fgs-statements/04153-2024-11-28_1030/fgs.pdf",
        "published": "2024-11-28",
        "updated": "2024-11-28",
        "coverage_start": "2024-11-28",
        "coverage_end": "2024-12-02",
        "coverage_note": "Overall flood risk LOW; Severn minor flooding probable until Saturday.",
        "rights": "Crown, Met Office and Environment Agency 2024; responder guidance. Metadata and short paraphrase only.",
        "licence_url": None,
        "sample_sha256": "e5267454276fbff6959e02496cea693b8c6ddd8b6ff6dbedd3b3173f27c25e59",
        "snippets": [
            "Flood Guidance Statement 28 November 2024: minor river flooding was probable on the Severn until Saturday as the peak moved downstream, with high levels ongoing on the lower River Severn until Friday; overall flood risk LOW.",
        ],
    },
    {
        "id": "ffc-fgs-2024-12-09",
        "title": "Flood Guidance Statement 10:30, 9 December 2024",
        "publisher": "Flood Forecasting Centre (Met Office and Environment Agency)",
        "kind": "flood_guidance_statement",
        "url": "https://assets.ffc-environment-agency.fgs.metoffice.gov.uk/fgs-statements/04170-2024-12-09_1030/fgs.pdf",
        "published": "2024-12-09",
        "updated": "2024-12-09",
        "coverage_start": "2024-12-09",
        "coverage_end": "2024-12-13",
        "coverage_note": "Storm Darragh aftermath; overall flood risk LOW.",
        "rights": "Crown, Met Office and Environment Agency 2024; responder guidance. Metadata and short paraphrase only.",
        "licence_url": None,
        "sample_sha256": "66695839569ac914c1ff846c6e03ad75000b2a2341a65b644bbc1d724cc352c3",
        "snippets": [
            "Flood Guidance Statement 9 December 2024: minor river flooding impacts were expected on the River Severn until Wednesday following heavy rain from Storm Darragh; overall flood risk LOW.",
        ],
    },
    {
        "id": "ea-check-flooding-bewdley-station",
        "title": "River Severn level at Bewdley (Check for flooding)",
        "publisher": "Environment Agency / GOV.UK",
        "kind": "station_page",
        "url": "https://check-for-flooding.service.gov.uk/station/2001",
        "published": None,
        "updated": SNAPSHOT_DATE,
        "coverage_start": None,
        "coverage_end": None,
        "coverage_note": "Live station page; only stable normal-range/record facts are snippeted, not the live level.",
        "rights": "GOV.UK service content; metadata and short paraphrase only. Live levels are not archived here.",
        "licence_url": None,
        "sample_sha256": "e3c2e8d30b298c2498bc8700a5c83f741ca7f320e47d28c86a46e2cfa688c3b7",
        "snippets": [
            "Check for flooding lists the River Severn at Bewdley normal range as 0.21 m to 3.30 m, with the highest recorded level 5.56 m on 2 November 2000 and property flooding possible above 4.00 m.",
        ],
    },
    {
        "id": "ea-check-flooding-severnside-bewdley-area",
        "title": "River Severn at Severnside, Bewdley flood warning area",
        "publisher": "Environment Agency / GOV.UK",
        "kind": "flood_area_page",
        "url": "https://check-for-flooding.service.gov.uk/target-area/031FWFSE360",
        "published": None,
        "updated": SNAPSHOT_DATE,
        "coverage_start": None,
        "coverage_end": None,
        "coverage_note": "Live warning-area page for code 031FWFSE360; warning status at retrieval is not archived as a fact.",
        "rights": "GOV.UK service content; metadata and short paraphrase only.",
        "licence_url": None,
        "sample_sha256": "ec31171c9a5b15c94546ca6b34efe41bd1e6d960ecd99865d7614459ab218d05",
        "snippets": [
            "The Check for flooding flood warning area page 031FWFSE360 is titled 'River Severn at Severnside, Bewdley'.",
        ],
    },
]

# --------------------------------------------------------------------------
# EA flood-monitoring API snapshot, retrieved 2026-12-20 (OGL v3.0).
# Stations verified with search=<name>&riverName=River Severn; stage
# scales from /id/stations/{id}/stageScale.  Downstream order is the
# curated river-course sequence for these nine stations (derived).
# --------------------------------------------------------------------------
STATIONS = [
    # ref, label, town, catchment, lat, long, easting, northing, opened,
    # measures, typical_low, typical_high, datum_m, max_value, max_time
    ("2005", "Montford", "Montford", "Severn Uplands", 52.724474, -2.872198,
     341190, 314450, "1952-04-28", "flow m3/s; level Stage mASD",
     0.287, 4.8, 52, 7.027, "2022-10-21T19:30:00"),
    ("2077", "Welsh Bridge", "Shrewsbury", "Severn Uplands", 52.709797, -2.75808,
     348880, 312730, "1985-12-27", "level Stage mASD",
     0.422, 2.7, 46.972, 5.252, "2000-11-01T10:15:00"),
    ("2134", "Buildwas", "Buildwas", "Worcestershire Middle Severn", 52.636354, -2.524962,
     364570, 304420, "1977-09-07", "flow m3/s; level Stage mASD",
     0.424, 3.4, 36, 7.037, "2000-11-02T00:00:00"),
    ("2180", "Bridgnorth", "Bridgnorth", "Worcestershire Middle Severn", 52.534933, -2.415835,
     371890, 293090, "1985-11-08", "level Stage mASD",
     0.521, 3.6, 27, 5.264, "2000-11-02T05:45:00"),
    ("2001", "Bewdley", "Bewdley", "Worcestershire Middle Severn", 52.383563, -2.322438,
     378150, 276220, "1921-04-01", "flow m3/s; level Stage mASD",
     0.207, 3.3, 17, 5.563, "2000-11-02T11:00:00"),
    ("2642", "Worcester (Barbourne)", "Worcester", "Worcestershire Middle Severn",
     52.206967, -2.235272, 384019, 256554, "2005-11-04", "level Stage mASD",
     0.548, 3.35, 10, 5.791, "2020-02-26T22:30:00"),
    ("2032", "Saxons Lode", "Naunton", "Severn Vale", 52.049661, -2.200744,
     386330, 239050, "1970-06-05", "flow m3/s; level Stage mASD",
     0.417, 4.0, 7.5, 5.925, "2007-07-22T14:15:00"),
    ("2087", "Mythe Bridge", "The Mythe", "Severn Vale", 52.00171, -2.163093,
     388900, 233710, "1989-04-21", "level Stage mASD",
     0.406, 2.8, 7.5, 5.498, "2007-07-22T16:15:00"),
    ("2057", "Haw Bridge", "Apperley", "Severn Vale", 51.948918, -2.227065,
     384490, 227850, "1971-07-01", "level Stage mASD",
     0.533, 4.5, 6, 6.228, "2007-07-23T07:00:00"),
]
STATION_KEYS = ["station_reference", "label", "town", "catchment", "latitude",
                "longitude", "easting", "northing", "date_opened", "measures",
                "typical_range_low_m", "typical_range_high_m", "datum_m",
                "max_on_record_m", "max_on_record_time"]
STATIONS = [dict(zip(STATION_KEYS, row)) for row in STATIONS]
# Downstream sequence (list order above): Montford -> Welsh Bridge ->
# Buildwas -> Bridgnorth -> Bewdley -> Worcester -> Saxons Lode ->
# Mythe Bridge -> Haw Bridge.

# EA flood areas snapshot: all 64 areas with riverOrSea exactly
# "River Severn" in data/sample/ea_severn_flood_areas.json (EA
# flood-monitoring API snapshot 2026-12-20, OGL v3.0), with label,
# county string and coordinates as published.  The first 17 keep their
# curated station association (name/town matching, derived, not an
# EA-published station link); the remaining 47 have no station
# association asserted.  County strings may list several counties.
FLOOD_AREAS = [
    # code, label, county, associated station refs, latitude, longitude
    ('031FWFSE190', 'River Severn at Shrawardine, Montford Bridge and Mytton', 'Shropshire', ['2005'], 52.72559, -2.87002),
    ('031FWFSE200', 'River Severn at Shrewsbury', 'Shropshire', ['2077'], 52.71383, -2.76053),
    ('031FWFSE210', 'River Severn at Frankwell, Shrewsbury', 'Shropshire', ['2077'], 52.71095, -2.75791),
    ('031FWFSE240', 'River Severn at Buildwas', 'Shropshire', ['2134'], 52.63585, -2.54058),
    ('031FWFSE290', 'River Severn at Bridgnorth', 'Shropshire', ['2180'], 52.53449, -2.41435),
    ('031FWFSE300', 'River Severn at Wellmeadow Estate, Bridgnorth', 'Shropshire', ['2180'], 52.5298, -2.41401),
    ('031FWFSE340', 'River Severn at Northwood, Bewdley', 'Worcestershire', ['2001'], 52.39321, -2.32878),
    ('031FWFSE350', 'River Severn at Bewdley, Blackstone and Stourport', 'Worcestershire', ['2001'], 52.33271, -2.2771),
    ('031FWFSE360', 'River Severn at Severnside, Bewdley', 'Worcestershire', ['2001'], 52.37482, -2.31301),
    ('031FWFSE370', 'River Severn at Wribbenhall, Bewdley', 'Worcestershire', ['2001'], 52.37618, -2.31198),
    ('031FWFSE430', 'River Severn in North Worcester', 'Worcestershire', ['2642'], 52.20997, -2.23918),
    ('031FWFSE440', 'River Severn at Hylton Road, Worcester', 'Worcestershire', ['2642'], 52.19393, -2.23341),
    ('031FWFSE450', 'River Severn in South Worcester', 'Worcestershire', ['2642'], 52.18092, -2.22459),
    ('031FWFSE480', 'R Severn - Hanley Castle, Rectory Rd & Saxons Lode', 'Worcestershire', ['2032'], 52.0562, -2.21454),
    ('031FWFSE530', 'River Severn at Chaceley and Haw Bridge', 'Gloucestershire', ['2057'], 51.9567, -2.22099),
    ('031FWFSE545', 'River Severn at Deerhurst', 'Gloucestershire', ['2057'], 51.96755, -2.18759),
    ('031FWFSE550', 'River Severn at Apperley and The Leigh', 'Gloucestershire', ['2057'], 51.93953, -2.19669),
    ('031FWBSE570', 'River Severn at Sandhurst and Maisemore', 'Gloucestershire', [], 51.89378, -2.25333),
    ('031FWBSE590', 'River Severn at Gloucester', 'Gloucestershire', [], 51.87063, -2.24891),
    ('031FWBSE600', 'River Severn at Alney Island, Gloucester', 'Gloucestershire', [], 51.87218, -2.2597),
    ('031FWBSE610', 'River Severn at Hempsted', 'Gloucestershire', [], 51.85586, -2.27226),
    ('031FWBSE620', 'River Severn at Minsterworth and Stonebench', 'Gloucestershire', [], 51.84758, -2.3348),
    ('031FWFSE180', 'River Severn at Pentre', 'Shropshire', [], 52.75071, -2.94215),
    ('031FWFSE220', 'River Severn at the Showground and The Quarry, Shrewsbury', 'Shropshire', [], 52.71575, -2.76337),
    ('031FWFSE230', 'River Severn at Coleham Head, Shrewsbury', 'Shropshire', [], 52.70773, -2.74419),
    ('031FWFSE250', 'River Severn at Ironbridge and Jackfield', 'Shropshire, Telford and Wrekin', [], 52.62102, -2.45658),
    ('031FWFSE260', 'River Severn at the Wharfage, Ironbridge', 'Telford and Wrekin', [], 52.62892, -2.48956),
    ('031FWFSE270', 'River Severn at Sutton Wharf', 'Shropshire', [], 52.60761, -2.4293),
    ('031FWFSE280', 'River Severn at Fort Pendlestone and Severn Hall', 'Shropshire', [], 52.55133, -2.40851),
    ('031FWFSE310', 'River Severn at Quatford', 'Shropshire', [], 52.51459, -2.39137),
    ('031FWFSE320', 'River Severn at Hampton Loade and Highley', 'Shropshire, Worcestershire', [], 52.44014, -2.36585),
    ('031FWFSE330', 'River Severn at Upper Arley', 'Worcestershire', [], 52.41619, -2.34447),
    ('031FWFSE380', 'River Severn at Severn Bank Park', 'Worcestershire', [], 52.35489, -2.31193),
    ('031FWFSE390', 'River Severn Sandy Lane and Severnside, Stourport', 'Worcestershire', [], 52.32627, -2.26762),
    ('031FWFSE400', 'River Severn at Larford, Riverlands and Holt Fleet', 'Worcestershire', [], 52.27049, -2.26556),
    ('031FWFSE410', 'River Severn at Hawford Wood and Bevere', 'Worcestershire', [], 52.23807, -2.23878),
    ('031FWFSE435', 'River Severn at Pitchcroft, North Worcester', 'Worcestershire', [], 52.20012, -2.23335),
    ('031FWFSE465', 'River Severn at Court Meadow, Kempsey and Callow End', 'Worcestershire', [], 52.14844, -2.22818),
    ('031FWFSE470', 'River Severn at Clifton and Severn Stoke', 'Worcestershire', [], 52.10933, -2.22762),
    ('031FWFSE475', 'River Severn at Hanley Road, Upton upon Severn', 'Worcestershire', [], 52.06701, -2.22287),
    ('031FWFSE485', 'River Severn at Waterside, Upton upon Severn', 'Worcestershire', [], 52.06377, -2.21626),
    ('031FWFSE490', 'River Severn at East Waterside, Upton upon Severn', 'Worcestershire', [], 52.06599, -2.21221),
    ('031FWFSE495', 'River Severn at Dunns Lane, Upton upon Severn', 'Worcestershire', [], 52.06353, -2.21405),
    ('031FWFSE500', 'River Severn at Uckinghall', 'Worcestershire', [], 52.04039, -2.1952),
    ('031FWFSE505', 'River Severn at New Street and Backfields Lane, Upton upon Severn', 'Worcestershire', [], 52.06255, -2.21936),
    ('031FWFSE510', 'River Severn at Bushley', 'Gloucestershire, Worcestershire', [], 52.00775, -2.17786),
    ('031FWFSE515', 'River Severn at Ryall', 'Worcestershire', [], 52.06327, -2.20347),
    ('031FWFSE520', 'River Severn at Tewkesbury', 'Gloucestershire, Worcestershire', [], 51.99171, -2.14531),
    ('031FWFSE525', 'River Severn at Severn Ham, Tewkesbury', 'Gloucestershire, Worcestershire', [], 51.9939, -2.16923),
    ('031FWFSE535', 'River Severn at Upton upon Severn', 'Worcestershire', [], 52.05962, -2.21178),
    ('031FWFSE540', 'River Severn at Abbots Court, Deerhurst', 'Gloucestershire', [], 51.96677, -2.19367),
    ('031FWFSE560', 'River Severn at Ashleworth', 'Gloucestershire', [], 51.92776, -2.25724),
    ('031FWFSE580', 'River Severn at Twigworth and Longford', 'Gloucestershire', [], 51.88596, -2.23584),
    ('031FWTSE630', 'Tidal Severn from Elmore to Rodley', 'Gloucestershire', [], 51.82049, -2.35489),
    ('031FWTSE640', 'Epney on the Severn Estuary', 'Gloucestershire', [], 51.79671, -2.33036),
    ('031FWTSE650', 'Severn Estuary at Frampton, Upper Framilode & Saul', 'Gloucestershire', [], 51.7781, -2.36546),
    ('031FWTSE660', 'Framilode and Priding on the Severn Estuary', 'Gloucestershire', [], 51.79245, -2.37406),
    ('031FWTSE670', 'Arlingham on the Severn Estuary', 'Gloucestershire', [], 51.79699, -2.42488),
    ('031FWTSE680', 'Westbury, Broadoak and Newnham on the Severn Estuary', 'Gloucestershire', [], 51.82195, -2.41894),
    ('031FWTSE690', 'Slimbridge on the Severn Estuary', 'Gloucestershire', [], 51.73875, -2.39635),
    ('031FWTSE700', 'Purton on the Severn Estuary', 'Gloucestershire', [], 51.73813, -2.44594),
    ('031FWTSE710', 'Sharpness and Lydney Harbour on the Severn Estuary', 'Gloucestershire', [], 51.71315, -2.50278),
    ('031WAF103', 'River Severn in Shropshire', 'Shropshire, Telford and Wrekin, Worcestershire', [], 52.68705, -2.6954),
    ('031WAF108', 'River Severn in Worcestershire', 'Gloucestershire, Shropshire, Worcestershire', [], 52.17335, -2.23989),
]

# --------------------------------------------------------------------------
# Historic Flood Warnings derived aggregates (July 2026 edition,
# downloaded 2026-12-20 to /tmp only; OGL v3.0, EA attribution in the
# generated corpus/historic_flood_warnings_aggregates.json).  Rows are
# warning *messages*, not distinct flood events.  Normalized severity
# folds TYPE case variants and Update prefixes; Flood Watch is the
# pre-2010 name for Flood Alert.  Severn subset = CODE in the 64
# current EA flood areas above; broader name match (area name contains
# "Severn") additionally includes retired codes, Welsh reaches and
# Severn Estuary areas, and is reported only as a caveat.
# --------------------------------------------------------------------------
HISTORIC_PER_AREA = {
    # code: (messages, severe, warning, alert_incl_watch, updates,
    #        first_message_date, last_message_date)  # severity incl. updates
    '031FWBSE570': (52, 1, 51, 0, 9, '2012-11-26', '2026-02-23'),
    '031FWBSE590': (9, 0, 9, 0, 1, '2012-11-26', '2024-02-11'),
    '031FWBSE600': (5, 1, 4, 0, 1, '2014-02-13', '2024-01-04'),
    '031FWBSE610': (14, 1, 13, 0, 3, '2012-11-26', '2024-02-10'),
    '031FWBSE620': (21, 3, 18, 0, 4, '2014-01-02', '2024-10-18'),
    '031FWFSE180': (20, 0, 20, 0, 0, '2011-02-06', '2025-11-15'),
    '031FWFSE190': (21, 0, 21, 0, 2, '2011-02-06', '2024-12-08'),
    '031FWFSE200': (25, 3, 22, 0, 5, '2011-02-06', '2025-11-16'),
    '031FWFSE210': (3, 0, 3, 0, 0, '2023-01-05', '2023-10-20'),
    '031FWFSE220': (53, 0, 53, 0, 10, '2011-02-06', '2025-12-10'),
    '031FWFSE230': (2, 0, 2, 0, 1, '2023-01-13', '2023-01-13'),
    '031FWFSE240': (3, 0, 3, 0, 0, '2020-02-24', '2022-02-21'),
    '031FWFSE250': (30, 0, 30, 0, 5, '2011-02-07', '2025-11-16'),
    '031FWFSE260': (13, 4, 9, 0, 5, '2020-02-18', '2024-12-09'),
    '031FWFSE270': (7, 0, 7, 0, 0, '2014-02-11', '2024-01-03'),
    '031FWFSE280': (10, 0, 10, 0, 0, '2014-02-10', '2024-12-09'),
    '031FWFSE290': (26, 0, 26, 0, 2, '2011-02-08', '2025-11-16'),
    '031FWFSE300': (0, 0, 0, 0, 0, None, None),
    '031FWFSE310': (30, 0, 30, 0, 4, '2011-02-08', '2025-11-16'),
    '031FWFSE320': (29, 0, 29, 0, 4, '2011-02-08', '2025-11-16'),
    '031FWFSE330': (15, 0, 15, 0, 0, '2011-02-08', '2024-12-09'),
    '031FWFSE340': (15, 0, 15, 0, 1, '2011-02-08', '2024-12-09'),
    '031FWFSE350': (14, 0, 14, 0, 3, '2014-02-08', '2024-12-09'),
    '031FWFSE360': (2, 0, 2, 0, 0, '2023-01-13', '2023-10-20'),
    '031FWFSE370': (22, 1, 21, 0, 10, '2020-02-16', '2024-12-07'),
    '031FWFSE380': (5, 0, 5, 0, 0, '2011-02-08', '2020-02-26'),
    '031FWFSE390': (21, 0, 21, 0, 2, '2011-02-08', '2025-11-17'),
    '031FWFSE400': (20, 0, 20, 0, 1, '2011-02-08', '2024-12-09'),
    '031FWFSE410': (23, 0, 23, 0, 2, '2011-02-08', '2026-02-08'),
    '031FWFSE430': (24, 0, 24, 0, 2, '2012-11-25', '2026-02-08'),
    '031FWFSE435': (29, 0, 29, 0, 4, '2013-12-25', '2026-02-06'),
    '031FWFSE440': (0, 0, 0, 0, 0, None, None),
    '031FWFSE450': (31, 0, 31, 0, 4, '2012-11-25', '2026-02-06'),
    '031FWFSE465': (47, 0, 47, 0, 6, '2012-04-30', '2026-02-13'),
    '031FWFSE470': (29, 0, 29, 0, 2, '2012-04-30', '2026-02-07'),
    '031FWFSE475': (33, 0, 33, 0, 1, '2012-11-24', '2026-02-06'),
    '031FWFSE480': (28, 0, 28, 0, 2, '2012-11-24', '2026-02-06'),
    '031FWFSE485': (3, 1, 2, 0, 0, '2020-02-17', '2023-10-21'),
    '031FWFSE490': (28, 0, 28, 0, 2, '2012-11-25', '2026-02-07'),
    '031FWFSE495': (13, 0, 13, 0, 1, '2012-11-26', '2024-11-25'),
    '031FWFSE500': (1, 1, 0, 0, 0, '2020-02-17', '2020-02-17'),
    '031FWFSE505': (4, 1, 3, 0, 0, '2020-02-17', '2023-10-21'),
    '031FWFSE510': (15, 0, 15, 0, 0, '2012-12-23', '2025-01-07'),
    '031FWFSE515': (0, 0, 0, 0, 0, None, None),
    '031FWFSE520': (17, 0, 17, 0, 1, '2012-11-25', '2025-01-07'),
    '031FWFSE525': (59, 0, 59, 0, 8, '2012-07-08', '2026-02-28'),
    '031FWFSE530': (30, 0, 30, 0, 2, '2012-11-25', '2025-12-19'),
    '031FWFSE535': (0, 0, 0, 0, 0, None, None),
    '031FWFSE540': (32, 0, 32, 0, 2, '2012-04-30', '2025-12-19'),
    '031FWFSE545': (0, 0, 0, 0, 0, None, None),
    '031FWFSE550': (48, 0, 48, 0, 6, '2012-04-30', '2026-03-01'),
    '031FWFSE560': (9, 0, 9, 0, 0, '2019-10-27', '2024-02-10'),
    '031FWFSE580': (10, 0, 10, 0, 2, '2012-11-27', '2024-02-10'),
    '031FWTSE630': (15, 3, 12, 0, 2, '2014-01-02', '2024-10-18'),
    '031FWTSE640': (5, 1, 4, 0, 1, '2014-01-02', '2022-02-18'),
    '031FWTSE650': (5, 1, 4, 0, 1, '2014-01-02', '2022-02-18'),
    '031FWTSE660': (7, 1, 6, 0, 2, '2014-01-02', '2022-02-18'),
    '031FWTSE670': (2, 0, 2, 0, 1, '2014-01-02', '2014-01-02'),
    '031FWTSE680': (15, 3, 12, 0, 2, '2014-01-02', '2024-03-12'),
    '031FWTSE690': (2, 0, 2, 0, 0, '2014-01-02', '2014-01-02'),
    '031FWTSE700': (2, 0, 2, 0, 0, '2014-01-02', '2014-01-02'),
    '031FWTSE710': (2, 0, 2, 0, 0, '2014-01-02', '2014-01-02'),
    '031WAF103': (191, 0, 0, 191, 25, '2006-03-27', '2026-03-13'),
    '031WAF108': (122, 0, 0, 122, 12, '2006-11-26', '2026-02-28'),
}
HISTORIC_SUMMARIES = {
    "global": {
        "messages": 85993, "distinct_codes": 4553,
        "distinct_area_names": 5301, "distinct_ea_operational_areas": 59,
        "date_min": "2006-01-31", "date_max": "2026-06-25",
        "update_messages": 7617,
        "raw_type_counts": {"Flood Alert": 43325, "Flood Warning": 19597,
                             "Flood Watch": 11032, "Flood alert": 3011,
                             "Flood warning": 923, "Severe Flood Warning": 485,
                             "Severe flood warning": 3,
                             "Update Flood Alert": 5535,
                             "Update Flood Warning": 2071,
                             "Update Severe Flood Warning": 11},
        "normalized_severity_incl_updates": {
            "flood_alert_incl_flood_watch": 62903, "flood_warning": 22591,
            "severe_flood_warning": 499},
        "by_year": {"2006": 2244, "2007": 4006, "2008": 3896, "2009": 2273,
                     "2010": 1892, "2011": 1267, "2012": 5859, "2013": 3758,
                     "2014": 5353, "2015": 3702, "2016": 3974, "2017": 2554,
                     "2018": 3270, "2019": 5616, "2020": 6761, "2021": 4266,
                     "2022": 3195, "2023": 6361, "2024": 9297, "2025": 4250,
                     "2026": 2199},
    },
    "severn_subset": {
        "messages": 1368, "distinct_codes": 59,
        "date_min": "2006-03-27", "date_max": "2026-03-13",
        "update_messages": 166,
        "codes_absent": ["031FWFSE300", "031FWFSE440", "031FWFSE515",
                         "031FWFSE535", "031FWFSE545"],
        "raw_type_counts": {"Flood Alert": 170, "Flood Warning": 857,
                             "Flood Watch": 90, "Flood alert": 16,
                             "Flood warning": 46, "Severe Flood Warning": 23,
                             "Update Flood Alert": 37,
                             "Update Flood Warning": 126,
                             "Update Severe Flood Warning": 3},
        "normalized_severity_incl_updates": {
            "flood_alert_incl_flood_watch": 313, "flood_warning": 1029,
            "severe_flood_warning": 26},
        "ea_operational_areas": {"MID - West": 440, "West Midlands": 30,
                                  "West Midlands - West": 898},
        "by_year": {"2006": 15, "2007": 42, "2008": 20, "2009": 7,
                     "2010": 6, "2011": 21, "2012": 74, "2013": 58,
                     "2014": 118, "2015": 26, "2016": 50, "2017": 11,
                     "2018": 28, "2019": 110, "2020": 187, "2021": 79,
                     "2022": 83, "2023": 156, "2024": 188, "2025": 59,
                     "2026": 30},
    },
    "broader_name_match": {
        "messages": 2363, "distinct_codes": 118,
        "date_min": "2006-03-27", "date_max": "2026-04-04",
        "update_messages": 259,
        "raw_type_counts": {"Flood Alert": 684, "Flood Warning": 1085,
                             "Flood Watch": 216, "Flood alert": 40,
                             "Flood warning": 46, "Severe Flood Warning": 33,
                             "Update Flood Alert": 128,
                             "Update Flood Warning": 128,
                             "Update Severe Flood Warning": 3},
        "normalized_severity_incl_updates": {
            "flood_alert_incl_flood_watch": 1068, "flood_warning": 1259,
            "severe_flood_warning": 36},
        "ea_operational_areas": {"MID - Lower Severn": 97, "MID - West": 798,
                                  "SW - North Wessex": 122, "Wessex": 2,
                                  "Wessex - North": 105, "West Midlands": 40,
                                  "West Midlands - West": 1199},
        "by_year": {"2006": 56, "2007": 143, "2008": 118, "2009": 48,
                     "2010": 28, "2011": 33, "2012": 115, "2013": 93,
                     "2014": 182, "2015": 83, "2016": 107, "2017": 36,
                     "2018": 70, "2019": 160, "2020": 258, "2021": 115,
                     "2022": 120, "2023": 214, "2024": 253, "2025": 89,
                     "2026": 42},
    },
}
# Severe messages (incl. updates) in the Severn subset, grouped by
# calendar date and code; every group has exactly one message.
HISTORIC_SEVERE_BY_DATE_CODE = [
    ("2014-01-02", "031FWBSE620"), ("2014-01-02", "031FWTSE630"),
    ("2014-01-02", "031FWTSE680"), ("2014-01-31", "031FWBSE620"),
    ("2014-01-31", "031FWTSE630"), ("2014-01-31", "031FWTSE680"),
    ("2014-02-13", "031FWBSE600"), ("2020-02-17", "031FWFSE485"),
    ("2020-02-17", "031FWFSE500"), ("2020-02-17", "031FWFSE505"),
    ("2020-02-18", "031FWFSE260"), ("2020-02-23", "031FWFSE200"),
    ("2020-02-24", "031FWFSE200"), ("2020-02-24", "031FWFSE260"),
    ("2020-02-25", "031FWFSE200"), ("2020-02-26", "031FWFSE260"),
    ("2022-02-17", "031FWBSE570"), ("2022-02-17", "031FWBSE610"),
    ("2022-02-17", "031FWBSE620"), ("2022-02-17", "031FWTSE630"),
    ("2022-02-17", "031FWTSE640"), ("2022-02-17", "031FWTSE650"),
    ("2022-02-17", "031FWTSE660"), ("2022-02-17", "031FWTSE680"),
    ("2022-02-21", "031FWFSE260"), ("2022-02-21", "031FWFSE370"),
]
# Graph-event windows: (event_id, start, end, subset messages,
# subset distinct codes, subset severe incl. updates, subset updates,
# broader name-match messages, broader distinct codes)
HISTORIC_EVENT_WINDOWS = [
    ("event-2007-07-severn", "2007-07-22", "2007-07-23", 0, 0, 0, 0, 1, 1),
    ("event-2020-02-dennis-severn", "2020-02-15", "2020-02-29",
     98, 44, 9, 28, 102, 46),
    ("event-2024-01-henk-severn", "2024-01-02", "2024-01-07",
     31, 23, 0, 12, 33, 25),
    ("event-2024-11-12-severn", "2024-11-28", "2024-12-13",
     31, 30, 0, 1, 34, 32),
]
WARNING_LEVEL_HISTORIC_KEYS = {
    "severe-flood-warning": "severe_flood_warning",
    "flood-warning": "flood_warning",
    "flood-alert": "flood_alert_incl_flood_watch",
}


WARNING_LEVELS = [
    ("severe-flood-warning", "Severe Flood Warning", "Severe flooding. Danger to life."),
    ("flood-warning", "Flood Warning", "Flooding is expected. Immediate action required."),
    ("flood-alert", "Flood Alert", "Flooding is possible. Be prepared."),
]

EVENTS = [
    # id, name, start, end, evidence_ref, documenting docs, station refs (max-on-record)
    ("event-2000-10-severn", "October/November 2000 River Severn floods",
     "2000-10-01T00:00:00+00:00", "2000-11-30T23:59:59+00:00",
     "ea-recorded-flood-outlines-guidance",
     ["ea-recorded-flood-outlines-guidance", "ea-flood-asset-repairs-2020"],
     ["2077", "2134", "2180", "2001"]),
    ("event-2007-07-severn", "July 2007 River Severn flooding (station records)",
     "2007-07-22T00:00:00+00:00", "2007-07-23T23:59:59+00:00",
     "ea-api:stageScale maxOnRecord 2007-07-22/23",
     [], ["2032", "2087", "2057"]),
    ("event-2020-02-dennis-severn", "February 2020 Storm Dennis River Severn flooding",
     "2020-02-15T00:00:00+00:00", "2020-02-29T23:59:59+00:00",
     "metoffice-storm-dennis-2020",
     ["metoffice-storm-dennis-2020", "ea-storm-dennis-news-2020",
      "ffc-fgs-2020-02-24", "ffc-fgs-2020-02-27", "ea-flood-asset-repairs-2020"],
     ["2642"]),
    ("event-2024-01-henk-severn", "January 2024 Storm Henk River Severn flooding",
     "2024-01-02T00:00:00+00:00", "2024-01-07T23:59:59+00:00",
     "metoffice-storm-henk-2024",
     ["metoffice-storm-henk-2024", "ffc-annual-review-2023-2024",
      "ea-fcerm-report-2023-2024"],
     []),
    ("event-2024-11-12-severn", "November-December 2024 River Severn high levels",
     "2024-11-28T00:00:00+00:00", "2024-12-13T23:59:59+00:00",
     "ffc-fgs-2024-11-28",
     ["ffc-fgs-2024-11-28", "ffc-fgs-2024-12-09"],
     []),
]

# Report -> station mentions supported by the snippets above.
REPORT_STATION_MENTIONS = {
    "ea-storm-dennis-news-2020": ["2077", "2001", "2180"],
    "ffc-fgs-2020-02-24": ["2077", "2001"],
    "ffc-fgs-2020-02-27": ["2001", "2642"],
    "ea-fcerm-report-2023-2024": ["2001"],
    "ea-check-flooding-bewdley-station": ["2001"],
}
REPORT_LOCATION_MENTIONS = {
    "ea-severn-frmp-2021-2027": ["severn-rbd-england"],
    "ea-river-severn-cfmp-2009": ["severn-rbd-england"],
    "metoffice-storm-henk-2024": ["west-midlands"],
}


def station_uri(ref: str) -> str:
    return f"{EA_API}/id/stations/{ref}"


def flood_area_uri(code: str) -> str:
    return f"{EA_API}/id/floodAreas/{code}"


def haversine_km(a: dict, b: dict) -> float:
    lat1, lon1 = math.radians(a["latitude"]), math.radians(a["longitude"])
    lat2, lon2 = math.radians(b["latitude"]), math.radians(b["longitude"])
    d = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2)
    return round(2 * 6371.0088 * math.asin(math.sqrt(d)), 2)


def manifest_records() -> list[dict]:
    records = []
    for doc in DOCUMENTS:
        record = {k: v for k, v in doc.items() if k != "snippets"}
        record["snippet_count"] = len(doc["snippets"])
        record["retrieved"] = SNAPSHOT_DATE
        record["full_text_redistributed"] = False
        record["snippet_sha256"] = [
            hashlib.sha256(s.encode("utf-8")).hexdigest() for s in doc["snippets"]
        ]
        records.append(record)
    return records


def evidence_chunks() -> list[dict]:
    chunks = []
    for doc in DOCUMENTS:
        for index, snippet in enumerate(doc["snippets"], start=1):
            chunks.append({
                "evidence_id": f"doc:{doc['id']}:{index}",
                "document_id": doc["id"],
                "title": doc["title"],
                "source": doc["publisher"],
                "date": doc["published"],
                "url": doc["url"],
                "rights": doc["rights"],
                "text": snippet,
            })
    return chunks


def structured_facts() -> list[dict]:
    facts = []
    for st in STATIONS:
        facts.append({
            "evidence_id": f"station:{st['station_reference']}",
            "kind": "station",
            "title": f"River Severn at {st['label']} station {st['station_reference']}",
            "source": "Environment Agency flood-monitoring API",
            "date": SNAPSHOT_DATE,
            "url": station_uri(st["station_reference"]),
            "station_id": st["station_reference"],
            "fields": {k: str(v) for k, v in st.items()},
            "text": (
                f"EA station {st['station_reference']} {st['label']} on the River Severn "
                f"near {st['town']} in the {st['catchment']} catchment, opened "
                f"{st['date_opened']}, latitude {st['latitude']} longitude {st['longitude']}. "
                f"Measures: {st['measures']}. Typical range {st['typical_range_low_m']} m to "
                f"{st['typical_range_high_m']} m; station datum {st['datum_m']} m; "
                f"max on record {st['max_on_record_m']} m at {st['max_on_record_time']}."
            ),
        })
    for code, label, county, _refs, latitude, longitude in FLOOD_AREAS:
        total, severe, warning, alert, updates, first, last = \
            HISTORIC_PER_AREA[code]
        historic_text = (
            f" Historic Flood Warnings (July 2026 edition) has {total} "
            f"messages for this code"
            + (f" from {first} to {last}" if total else "")
            + f" ({severe} severe flood warning, {warning} flood warning, "
              f"{alert} flood alert including Flood Watch, {updates} "
              f"updates; severity counts include updates).")
        facts.append({
            "evidence_id": f"floodarea:{code}",
            "kind": "flood_area",
            "title": label,
            "source": "Environment Agency flood-monitoring API",
            "date": SNAPSHOT_DATE,
            "url": flood_area_uri(code),
            "station_id": None,
            "fields": {"flood_area_id": code, "county": county,
                       "river_or_sea": "River Severn",
                       "latitude": str(latitude),
                       "longitude": str(longitude),
                       "historic_messages": str(total),
                       "historic_severe_messages": str(severe),
                       "historic_warning_messages": str(warning),
                       "historic_alert_messages_incl_watch": str(alert),
                       "historic_update_messages": str(updates),
                       "historic_first_message_date": str(first),
                       "historic_last_message_date": str(last)},
            "text": (
                f"EA flood area {code} '{label}' is in {county}, river or sea "
                f"River Severn, latitude {latitude} longitude {longitude}."
                + historic_text
            ),
        })
    for level_id, name, meaning in WARNING_LEVELS:
        key = WARNING_LEVEL_HISTORIC_KEYS[level_id]
        severn_count = HISTORIC_SUMMARIES["severn_subset"][
            "normalized_severity_incl_updates"][key]
        global_count = HISTORIC_SUMMARIES["global"][
            "normalized_severity_incl_updates"][key]
        facts.append({
            "evidence_id": f"warninglevel:{level_id}",
            "kind": "warning_level",
            "title": name,
            "source": "Environment Agency Historic Flood Warnings metadata",
            "date": "2026-11-06",
            "url": DOCUMENTS[0]["url"],
            "station_id": None,
            "fields": {"warning_level": name, "meaning": meaning,
                       "historic_severn_subset_messages": str(severn_count),
                       "historic_global_messages": str(global_count)},
            "text": (
                f"EA flood warning code {name}: {meaning} Historic Flood "
                f"Warnings July 2026 edition contains {severn_count} such "
                f"messages for the 64 current River Severn flood areas and "
                f"{global_count} nationally (normalized severity including "
                f"updates; Flood Alert includes pre-2010 Flood Watch)."),
        })
    aggregate_facts = [
        ("historicwarnings:dataset", "Historic Flood Warnings dataset schema",
         {"sheet": "tblAllData", "messages": "85993",
          "fields": "DATE, AREA, CODE, WARNING / ALERT AREA NAME, TYPE",
          "date_min": "2006-01-31", "date_max": "2026-06-25",
          "distinct_codes": "4553"},
         "Historic Flood Warnings July 2026 edition sheet tblAllData has "
         "fields DATE, AREA, CODE, WARNING / ALERT AREA NAME and TYPE, "
         "85,993 message rows from 31 January 2006 to 25 June 2026, "
         "4,553 distinct target-area codes; DATE timezone is not stated "
         "in the documentation and CODE repeats across rows."),
        ("historicwarnings:severn-subset",
         "Historic Flood Warnings River Severn subset aggregates",
         {"messages": "1368", "distinct_codes": "59", "area_codes": "64",
          "severe_messages": "26", "warning_messages": "1029",
          "alert_messages_incl_watch": "313", "update_messages": "166"},
         "For the 64 current EA flood areas with riverOrSea exactly River "
         "Severn, Historic Flood Warnings has 1,368 messages for 59 codes "
         "(5 codes absent) from 27 March 2006 to 13 March 2026: 26 severe, "
         "1,029 warning and 313 alert including Flood Watch messages, "
         "including 166 updates; rows are messages, not distinct events."),
        ("historicwarnings:severe-and-events",
         "Historic Flood Warnings Severn severe and event-window aggregates",
         {"severe_messages": "26", "severe_update_messages": "3",
          "storm_dennis_window_messages": "98",
          "storm_henk_window_messages": "31",
          "nov_dec_2024_window_messages": "31",
          "july_2007_window_subset_messages": "0"},
         "Severn-subset severe flood warning messages total 26 including "
         "3 updates (January 2014, February 2020, February 2022 clusters). "
         "Event-window subset messages: Storm Dennis 15-29 February 2020 "
         "98, Storm Henk 2-7 January 2024 31, 28 November-13 December "
         "2024 31, and 22-23 July 2007 zero under current codes because "
         "July 2007 severe warnings sit under retired codes."),
    ]
    for evidence_id, title, fields, text in aggregate_facts:
        facts.append({
            "evidence_id": evidence_id,
            "kind": "historic_warning_aggregate",
            "title": title,
            "source": "Environment Agency Historic Flood Warnings "
                      "(derived aggregates, OGL v3.0)",
            "date": "2026-07-02",
            "url": DOCUMENTS[0]["url"],
            "station_id": None,
            "fields": fields,
            "text": text,
        })
    return facts


def historic_aggregates() -> dict:
    """Derived Historic Flood Warnings aggregates (no raw rows)."""
    area_by_code = {code: (label, county)
                    for code, label, county, _r, _lat, _lon in FLOOD_AREAS}
    per_area = []
    for code in sorted(HISTORIC_PER_AREA):
        total, severe, warning, alert, updates, first, last = \
            HISTORIC_PER_AREA[code]
        label, county = area_by_code[code]
        per_area.append({
            "code": code, "label": label, "county": county,
            "messages": total,
            "normalized_severity_incl_updates": {
                "severe_flood_warning": severe,
                "flood_warning": warning,
                "flood_alert_incl_flood_watch": alert},
            "update_messages": updates,
            "first_message_date": first, "last_message_date": last,
        })
    return {
        "dataset": "Historic Flood Warnings",
        "publisher": "Environment Agency",
        "landing_page_url": DOCUMENTS[0]["url"],
        "download_url": DOCUMENTS[0]["download_url"],
        "retrieved": SNAPSHOT_DATE,
        "download": {
            "file_name": "Historic_Flood_Warnings.zip",
            "bytes": DOCUMENTS[0]["download_bytes"],
            "sha256": DOCUMENTS[0]["download_sha256"],
            "stored": "downloaded to /tmp only for aggregate computation; "
                      "ZIP, ODS and raw rows are not redistributed here",
            "contents": [
                {"file_name":
                 "202607 Historic Flood Warnings Documentation.odt",
                 "bytes": 275716},
                {"file_name":
                 "202607 Historic Flood Warnings \u2013 EA Only.ods",
                 "bytes": 3463034}],
            "edition": "July 2026 edition; documentation states coverage "
                       "from 26 January 2006 to the end of June 2026",
            "edition_note": "The corpus landing-page snapshot described a "
                            "September 2026 update, but the ZIP served by "
                            "the manifest download_url on 2026-12-20 was "
                            "the July 2026 edition; all aggregates here "
                            "are for that downloaded edition only.",
        },
        "licence": {
            "name": "Open Government Licence v3.0", "url": OGL_URL,
            "attribution": "Environment Agency copyright and/or database "
                           "right 2026. Contains Environment Agency "
                           "Historic Flood Warnings data licensed under "
                           "the Open Government Licence v3.0; aggregates "
                           "derived 2026-12-20.",
            "basis": "Dataset metadata use constraint in the corpus "
                     "manifest states Open Government Licence; only "
                     "derived aggregates/metadata are added here.",
        },
        "schema": {
            "sheet": "tblAllData",
            "fields": [
                {"name": "DATE",
                 "type": "datetime (timezone not stated)",
                 "description": "Date and time the warning was issued "
                                "from the flood warning system"},
                {"name": "AREA", "type": "string",
                 "description": "EA operational Area that issued the "
                                "warning message"},
                {"name": "CODE", "type": "string",
                 "description": "Target Area code for the flood "
                                "warning or flood alert area"},
                {"name": "WARNING / ALERT AREA NAME", "type": "string",
                 "description": "Target Area name"},
                {"name": "TYPE", "type": "string",
                 "description": "Severity of the flood warning "
                                "message sent"}],
            "documentation_unique_keys": "CODE (documentation claim; CODE "
                                         "repeats across message rows, "
                                         "so not a per-row unique key)",
            "type_values_note": "TYPE includes Update messages, case "
                                "variants, and pre-2010 Flood Watch "
                                "naming for flood alerts.",
        },
        "normalization": "Normalized severity folds TYPE case variants "
                         "and Update prefixes; update_messages is a "
                         "subset. Rows are messages, not distinct "
                         "flood events.",
        "global": HISTORIC_SUMMARIES["global"],
        "severn_subset": {
            "definition": "CODE in the 64 current EA flood areas with "
                          "riverOrSea exactly River Severn "
                          "(data/sample/ea_severn_flood_areas.json, EA "
                          "API snapshot 2026-12-20, OGL v3.0); includes "
                          "tidal/estuary-labelled areas listed under "
                          "that riverOrSea, excludes retired codes and "
                          "Welsh/estuary areas under other values.",
            **HISTORIC_SUMMARIES["severn_subset"],
            "area_codes": sorted(HISTORIC_PER_AREA),
            "per_area": per_area,
            "severe_messages_by_date_and_code": [
                {"date": date, "code": code, "messages": 1}
                for date, code in HISTORIC_SEVERE_BY_DATE_CODE],
            "event_windows": [
                {"event_id": event_id, "window_start": start,
                 "window_end": end, "messages": messages,
                 "distinct_codes": codes,
                 "severe_messages_incl_updates": severe,
                 "update_messages": updates,
                 "broader_name_match_messages": broader,
                 "broader_name_match_distinct_codes": broader_codes}
                for (event_id, start, end, messages, codes, severe,
                     updates, broader, broader_codes)
                in HISTORIC_EVENT_WINDOWS],
        },
        "broader_name_match": {
            "definition": "WARNING / ALERT AREA NAME contains Severn; "
                          "includes retired codes, Welsh reaches and "
                          "Severn Estuary areas. Caveat/comparison "
                          "only, not the Severn subset.",
            **HISTORIC_SUMMARIES["broader_name_match"],
        },
        "caveats": [
            "Message counts are not counts of distinct flood events or "
            "properties flooded.",
            "Current-area subset counts understate earlier decades "
            "because target-area codes were retired/replaced (July "
            "2007 severe warnings sit under retired codes).",
            "DATE timezone is not stated; aggregates use calendar "
            "dates as published.",
            "EA operational AREA labels change over time and are "
            "reported as published, not harmonised.",
        ],
    }


def graph_seed() -> dict:
    nodes, edges = [], []

    def node(key, label, properties):
        nodes.append({"key": key, "label": label, "properties": properties})

    def edge(rel, start, end, source_id, timestamp, evidence_ref,
             mode="metadata_snapshot", properties=None):
        edges.append({
            "rel_type": rel, "start_key": start, "end_key": end,
            "provenance": {"source_id": source_id,
                           "source_timestamp": timestamp,
                           "evidence_ref": evidence_ref,
                           "ingestion_mode": mode},
            "properties": properties or {},
        })

    node("river:severn", "River",
         {"river_id": "river-severn", "river_name": "River Severn"})
    locations = [
        ("severn-uplands", "Severn Uplands", "catchment"),
        ("worcestershire-middle-severn", "Worcestershire Middle Severn", "catchment"),
        ("severn-vale", "Severn Vale", "catchment"),
        ("shropshire", "Shropshire", "county"),
        ("worcestershire", "Worcestershire", "county"),
        ("gloucestershire", "Gloucestershire", "county"),
        ("telford-and-wrekin", "Telford and Wrekin", "county"),
        ("severn-rbd-england", "Severn river basin district (England)",
         "river_basin_district"),
        ("west-midlands", "West Midlands", "other"),
    ]
    for loc_id, name, level in locations:
        node(f"location:{loc_id}", "Location",
             {"location_id": loc_id, "location_name": name, "admin_level": level})
    catchment_key = {
        "Severn Uplands": "location:severn-uplands",
        "Worcestershire Middle Severn": "location:worcestershire-middle-severn",
        "Severn Vale": "location:severn-vale",
    }
    for st in STATIONS:
        key = f"station:{st['station_reference']}"
        node(key, "RiverStation", {
            "station_id": st["station_reference"],
            "station_name": st["label"],
            "town": st["town"],
            "catchment_name": st["catchment"],
            "river_name": "River Severn",
            "latitude": st["latitude"], "longitude": st["longitude"],
            "easting": st["easting"], "northing": st["northing"],
            "date_opened": st["date_opened"],
            "typical_range_low_m": st["typical_range_low_m"],
            "typical_range_high_m": st["typical_range_high_m"],
            "datum_m": st["datum_m"],
            "max_on_record_m": st["max_on_record_m"],
            "max_on_record_time": st["max_on_record_time"],
            "coordinate_evidence": station_uri(st["station_reference"]),
            "evidence_ref": f"station:{st['station_reference']}",
        })
        edge("STATION_ON_RIVER", key, "river:severn", "ea-flood-monitoring-api",
             f"{SNAPSHOT_DATE}T00:00:00+00:00", station_uri(st["station_reference"]))
        edge("LOCATED_IN", key, catchment_key[st["catchment"]],
             "ea-flood-monitoring-api", f"{SNAPSHOT_DATE}T00:00:00+00:00",
             station_uri(st["station_reference"]))
    for upstream, downstream in zip(STATIONS, STATIONS[1:]):
        up_key = f"station:{upstream['station_reference']}"
        down_key = f"station:{downstream['station_reference']}"
        edge("UPSTREAM_OF", up_key, down_key, "derived:river-course-order",
             f"{SNAPSHOT_DATE}T00:00:00+00:00",
             f"{station_uri(upstream['station_reference'])};{station_uri(downstream['station_reference'])}",
             properties={"derived": True,
                         "method": "curated downstream sequence of the nine EA "
                                   "stations along the River Severn course, "
                                   "checked against EA API coordinates"})
        edge("NEARBY_STATION", up_key, down_key, "derived:haversine-ea-coordinates",
             f"{SNAPSHOT_DATE}T00:00:00+00:00",
             f"{station_uri(upstream['station_reference'])};{station_uri(downstream['station_reference'])}",
             properties={"derived": True,
                         "distance_km": haversine_km(upstream, downstream),
                         "distance_method": "straight-line haversine from EA API "
                                            "lat/long (not river distance)",
                         "coordinates_verified": True})
    county_key = {"Shropshire": "location:shropshire",
                  "Worcestershire": "location:worcestershire",
                  "Gloucestershire": "location:gloucestershire",
                  "Telford and Wrekin": "location:telford-and-wrekin"}
    for code, label, county, refs, latitude, longitude in FLOOD_AREAS:
        key = f"floodarea:{code}"
        total, severe, warning, alert, updates, first, last = \
            HISTORIC_PER_AREA[code]
        node(key, "FloodArea", {
            "flood_area_id": code, "flood_area_name": label,
            "county": county, "river_or_sea": "River Severn",
            "latitude": latitude, "longitude": longitude,
            "coordinate_evidence": flood_area_uri(code),
            "historic_messages": total,
            "historic_severe_messages": severe,
            "historic_warning_messages": warning,
            "historic_alert_messages_incl_watch": alert,
            "historic_update_messages": updates,
            "historic_first_message_date": first,
            "historic_last_message_date": last,
            "historic_evidence_ref":
                "corpus/historic_flood_warnings_aggregates.json",
            "evidence_ref": f"floodarea:{code}",
        })
        edge("AREA_ON_RIVER", key, "river:severn", "ea-flood-monitoring-api",
             f"{SNAPSHOT_DATE}T00:00:00+00:00", flood_area_uri(code))
        for county_name in (part.strip() for part in county.split(",")):
            edge("LOCATED_IN", key, county_key[county_name],
                 "ea-flood-monitoring-api",
                 f"{SNAPSHOT_DATE}T00:00:00+00:00", flood_area_uri(code))
        for ref in refs:
            edge("ASSOCIATED_FLOOD_AREA", f"station:{ref}", key,
                 "derived:name-town-match", f"{SNAPSHOT_DATE}T00:00:00+00:00",
                 f"{station_uri(ref)};{flood_area_uri(code)}",
                 properties={"derived": True,
                             "method": "flood-area label names the station town/"
                                       "place; EA API does not publish a direct "
                                       "station-to-area link in this snapshot"})
    for doc in DOCUMENTS:
        node(f"report:{doc['id']}", "FloodReport", {
            "report_id": doc["id"], "title": doc["title"],
            "source_org": doc["publisher"], "url": doc["url"],
            "published_at": doc["published"], "rights": doc["rights"],
            "severn_relevance": "relevant",
            "relevance_method": "official document title/summary names the "
                                "River Severn, Severn basin, or EA flood "
                                "warning system used for Severn warnings",
            "relevance_evidence": f"doc:{doc['id']}:1",
            "evidence_ref": f"doc:{doc['id']}:1",
        })
    historic_windows = {row[0]: row for row in HISTORIC_EVENT_WINDOWS}
    for event_id, name, start, end, evidence_ref, doc_ids, station_refs in EVENTS:
        window = historic_windows.get(event_id)
        node(f"event:{event_id}", "FloodEvent", {
            "event_id": event_id, "event_name": name,
            "started_at": start, "ended_at": end,
            "evidence_ref": evidence_ref,
            "historic_severn_subset_messages":
                window[3] if window else None,
            "historic_severn_subset_distinct_codes":
                window[4] if window else None,
            "historic_coverage_note":
                "Historic Flood Warnings current-code subset messages "
                "with DATE in the event window; messages, not distinct "
                "events" if window else
                "before Historic Flood Warnings coverage (from "
                "26 January 2006); no historic warning count claimed",
            "historic_evidence_ref":
                "corpus/historic_flood_warnings_aggregates.json",
        })
        for doc_id in doc_ids:
            edge("DOCUMENTS_EVENT", f"report:{doc_id}", f"event:{event_id}",
                 doc_id, start, f"doc:{doc_id}:1", mode="historical_backfill")
        for ref in station_refs:
            edge("EXPERIENCED_FLOOD", f"station:{ref}", f"event:{event_id}",
                 "ea-flood-monitoring-api", start,
                 f"{station_uri(ref)}/stageScale",
                 mode="historical_backfill",
                 properties={"derived": True,
                             "method": "station maxOnRecord timestamp falls "
                                       "inside the event window"})
    for doc_id, refs in REPORT_STATION_MENTIONS.items():
        for ref in refs:
            edge("MENTIONS_STATION", f"report:{doc_id}", f"station:{ref}",
                 doc_id, f"{SNAPSHOT_DATE}T00:00:00+00:00", f"doc:{doc_id}:1",
                 mode="historical_backfill")
    for doc_id, loc_ids in REPORT_LOCATION_MENTIONS.items():
        for loc_id in loc_ids:
            edge("MENTIONS_LOCATION", f"report:{doc_id}", f"location:{loc_id}",
                 doc_id, f"{SNAPSHOT_DATE}T00:00:00+00:00", f"doc:{doc_id}:1",
                 mode="historical_backfill")
    # Historic Flood Warnings dataset -> events with subset messages in
    # the window (derived aggregate; July 2007 excluded because the
    # current-code subset has 0 messages there, retired codes only),
    # and -> West Midlands (EA operational AREA values for the subset).
    for event_id, start, end, messages, codes, _sev, _upd, _b, _bc in \
            HISTORIC_EVENT_WINDOWS:
        if not messages:
            continue
        edge("DOCUMENTS_EVENT", "report:ea-historic-flood-warnings",
             f"event:{event_id}", "ea-historic-flood-warnings",
             f"{start}T00:00:00+00:00",
             "corpus/historic_flood_warnings_aggregates.json",
             mode="historical_backfill",
             properties={"derived": True,
                         "method": f"{messages} Historic Flood Warnings "
                                   f"messages for {codes} current River "
                                   f"Severn flood-area codes with DATE "
                                   f"in {start}..{end}; messages are "
                                   f"not distinct flood events",
                         "historic_messages": messages,
                         "historic_distinct_codes": codes})
    edge("MENTIONS_LOCATION", "report:ea-historic-flood-warnings",
         "location:west-midlands", "ea-historic-flood-warnings",
         "2026-07-02T00:00:00+00:00",
         "corpus/historic_flood_warnings_aggregates.json",
         mode="historical_backfill",
         properties={"derived": True,
                     "method": "EA operational AREA values for the "
                               "1,368-message River Severn subset are "
                               "West Midlands - West (898), MID - West "
                               "(440) and West Midlands (30), as "
                               "published over time"})
    for level_id, name, meaning in WARNING_LEVELS:
        historic_key = WARNING_LEVEL_HISTORIC_KEYS[level_id]
        node(f"warninglevel:{level_id}", "WarningLevel", {
            "warning_level_id": level_id, "warning_level_name": name,
            "meaning": meaning, "evidence_ref": f"warninglevel:{level_id}",
            "historic_severn_subset_messages":
                HISTORIC_SUMMARIES["severn_subset"][
                    "normalized_severity_incl_updates"][historic_key],
            "historic_global_messages":
                HISTORIC_SUMMARIES["global"][
                    "normalized_severity_incl_updates"][historic_key],
            "historic_evidence_ref":
                "corpus/historic_flood_warnings_aggregates.json",
        })
        edge("DEFINED_IN", f"warninglevel:{level_id}",
             "report:ea-historic-flood-warnings",
             "ea-historic-flood-warnings", "2026-11-06T00:00:00+00:00",
             "doc:ea-historic-flood-warnings:2")
    return {
        "river": "River Severn, England",
        "snapshot_date": SNAPSHOT_DATE,
        "attribution": EA_ATTRIBUTION,
        "nodes": nodes, "edges": edges,
    }


def benchmark_items() -> list[dict]:
    """Verified questions; gold ids resolve to corpus/structured/graph evidence."""
    def item(item_id, question, qtype, reference, gold, key_phrases,
             multi_hop=False, station_id=None):
        return {"item_id": item_id, "question": question,
                "question_type": qtype, "reference_answer": reference,
                "gold_evidence_ids": gold, "key_phrases": key_phrases,
                "multi_hop": multi_hop, "station_id": station_id}

    return [
        item("severn-01", "Since when does the Historic Flood Warnings dataset list EA flood warnings, and how often is it updated?",
             "factual", "Since 26 January 2006, updated quarterly.",
             ["doc:ea-historic-flood-warnings:1"], ["26 january 2006", "quarterly"]),
        item("severn-02", "What do the three EA flood warning codes Severe Flood Warning, Flood Warning and Flood Alert mean?",
             "factual", "Severe: danger to life; Warning: flooding expected, immediate action; Alert: flooding possible, be prepared.",
             ["doc:ea-historic-flood-warnings:2"], ["danger to life", "immediate action", "be prepared"]),
        item("severn-03", "When did Recorded Flood Outlines records begin, and does absence of an outline mean an area never flooded?",
             "factual", "Records began in 1946; absence does not mean never flooded.",
             ["doc:ea-recorded-flood-outlines:2"], ["1946", "does not mean"]),
        item("severn-04", "Which Recorded Flood Outlines fields identify an outline, and what is the guidance example outline name for the Severn?",
             "factual", "REC_OUT_ID etc.; example 'October 2000 Floods on the Severn at Shrewsbury'.",
             ["doc:ea-recorded-flood-outlines-guidance:2"],
             ["rec out id", "october 2000 floods on the severn at shrewsbury"]),
        item("severn-05", "How many people does the Severn FRMP 2021 to 2027 say are at risk from rivers and the sea, and from surface water?",
             "structured_numerical", "193,729 rivers/sea; 328,847 surface water.",
             ["doc:ea-severn-frmp-2021-2027:2"], ["193 729", "328 847"]),
        item("severn-06", "When was the Severn river basin district flood risk management plan adopted?",
             "temporal", "12 December 2022.",
             ["doc:ea-severn-frmp-post-adoption:1"], ["12 december 2022"]),
        item("severn-07", "What did Storm Henk do to River Severn properties in the West Midlands in January 2024?",
             "factual", "Hundreds of properties near the Severn flooded, some for the fourth time that winter.",
             ["doc:metoffice-storm-henk-2024:2"], ["hundreds of properties", "fourth time"]),
        item("severn-08", "Which rivers reached their highest-ever levels during Storm Dennis, and how many EA warnings and alerts were issued?",
             "factual", "Wye and Severn; over 600 warnings and alerts.",
             ["doc:metoffice-storm-dennis-2020:2"], ["highest ever", "over 600"]),
        item("severn-09", "What level did the River Severn at Bewdley reach in February 2020 and in November 2000?",
             "structured_numerical", "5.48 m in Feb 2020; 5.56 m in Nov 2000.",
             ["doc:ea-flood-asset-repairs-2020:1"], ["5 48", "5 56"]),
        item("severn-10", "What is the typical range and max on record for the Bewdley station 2001?",
             "station", "Typical 0.207-3.3 m; max 5.563 m on 2000-11-02.",
             ["station:2001"], ["0 207", "3 3", "5 563"]),
        item("severn-11", "Which catchment is the Saxons Lode station in, when did it open, and what is its typical range high?",
             "station", "Severn Vale; opened 1970-06-05; typical high 4.0 m.",
             ["station:2032"], ["severn vale", "1970", "4 0"]),
        item("severn-12", "What measures does the Montford station record and what is its station datum?",
             "station", "Flow and level Stage; datum 52 m.",
             ["station:2005"], ["flow", "datum 52"]),
        item("severn-13", "What is EA flood area 031FWFSE360 called and which county is it in?",
             "factual", "River Severn at Severnside, Bewdley; Worcestershire.",
             ["floodarea:031FWFSE360"], ["severnside bewdley", "worcestershire"]),
        item("severn-14", "Which EA flood area code covers Hanley Castle, Rectory Road and Saxons Lode?",
             "factual", "031FWFSE480.",
             ["floodarea:031FWFSE480"], ["031fwfse480", "saxons lode"]),
        item("severn-15", "Which station is immediately downstream of Bewdley in the nine-station Severn sequence?",
             "geographic_relationship", "Worcester (Barbourne), station 2642.",
             ["graph:edge:UPSTREAM_OF:2001:2642"], ["bewdley", "upstream", "worcester"]),
        item("severn-16", "Which station is immediately upstream of Haw Bridge, and what is the straight-line distance between them?",
             "geographic_relationship", "Mythe Bridge; about 7.33 km straight-line.",
             ["graph:edge:UPSTREAM_OF:2087:2057", "graph:edge:NEARBY_STATION:2087:2057"],
             ["mythe bridge", "haw bridge"], multi_hop=True),
        item("severn-17", "Trace the downstream station order from Montford to Buildwas through the intermediate station.",
             "multi_hop", "Montford -> Welsh Bridge -> Buildwas.",
             ["graph:edge:UPSTREAM_OF:2005:2077", "graph:edge:UPSTREAM_OF:2077:2134"],
             ["montford", "welsh bridge", "buildwas"], multi_hop=True),
        item("severn-18", "Which flood warning areas are associated with the Bewdley station by name matching?",
             "multiple_evidence", "Northwood, Bewdley/Blackstone/Stourport, Severnside, Wribbenhall areas.",
             ["graph:edge:ASSOCIATED_FLOOD_AREA:2001:031FWFSE340",
              "graph:edge:ASSOCIATED_FLOOD_AREA:2001:031FWFSE350",
              "graph:edge:ASSOCIATED_FLOOD_AREA:2001:031FWFSE360",
              "graph:edge:ASSOCIATED_FLOOD_AREA:2001:031FWFSE370"],
             ["severnside", "wribbenhall"], multi_hop=True),
        item("severn-19", "Which reports document the February 2020 Storm Dennis Severn event and which station recorded its max on record then?",
             "multi_hop", "EA/Met Office/FFC Feb 2020 reports; Worcester (Barbourne) max 5.791 m 2020-02-26.",
             ["graph:edge:DOCUMENTS_EVENT:ea-storm-dennis-news-2020:event-2020-02-dennis-severn",
              "station:2642"],
             ["storm dennis", "5 791"], multi_hop=True),
        item("severn-20", "What did the Flood Guidance Statement of 27 February 2020 expect at Ironbridge, Bewdley and Worcester?",
             "temporal", "Severe flooding impacts that day, becoming significant from Friday.",
             ["doc:ffc-fgs-2020-02-27:1"], ["severe", "ironbridge bewdley and worcester"]),
        item("severn-21", "What was the overall flood risk and Severn expectation in the 9 December 2024 Flood Guidance Statement after Storm Darragh?",
             "temporal", "Overall LOW; minor Severn flooding until Wednesday.",
             ["doc:ffc-fgs-2024-12-09:1"], ["storm darragh", "low"]),
        item("severn-22", "How often are EA water levels usually monitored, and under what licence is the flood-monitoring API provided?",
             "factual", "Usually every 15 minutes; Open Government Licence.",
             ["doc:ea-flood-monitoring-api-catalogue:2"], ["15 minutes", "open government licence"]),
        item("severn-23", "Compare the typical range high of Welsh Bridge and Haw Bridge stations: which is higher and by how much?",
             "comparison", "Haw Bridge 4.5 m vs Welsh Bridge 2.7 m; Haw Bridge higher by 1.8 m.",
             ["station:2077", "station:2057"], ["2 7", "4 5"], multi_hop=True),
        item("severn-24", "What does the FFC annual review 2023 to 2024 say Storm Henk did to lower River Severn levels?",
             "factual", "Raised them to significant impact levels.",
             ["doc:ffc-annual-review-2023-2024:2"], ["storm henk", "significant impact"]),
        item("severn-25", "What is the normal range at Bewdley on Check for flooding and above what level is property flooding possible?",
             "structured_numerical", "0.21-3.30 m; property flooding possible above 4.00 m.",
             ["doc:ea-check-flooding-bewdley-station:1"], ["0 21", "4 00"]),
        item("severn-26", "Which catchment flood management plan sub-areas cover the middle and lower Severn corridor?",
             "factual", "Middle Severn Corridor; Lower Severn Corridor and Leadon Catchment.",
             ["doc:ea-river-severn-cfmp-2009:2"],
             ["middle severn corridor", "lower severn corridor"]),
        item("severn-27", "What is the current live water level of the River Thames at Kingston and its flood warning status today?",
             "insufficient_evidence",
             "Insufficient evidence: this corpus covers the River Severn only and archives no live levels.",
             [], []),
        item("severn-28", "What will the River Severn level at Bewdley be next Tuesday?",
             "insufficient_evidence",
             "Insufficient evidence: no forecast for next Tuesday is in the corpus.",
             [], []),
        item("severn-29", "Trace the downstream station order from Buildwas to Bewdley through the intermediate station.",
             "multi_hop", "Buildwas -> Bridgnorth -> Bewdley.",
             ["graph:edge:UPSTREAM_OF:2134:2180",
              "graph:edge:UPSTREAM_OF:2180:2001"],
             ["buildwas", "bridgnorth", "bewdley"], multi_hop=True),
        item("severn-30", "Trace the downstream station order from Saxons Lode to Haw Bridge through the intermediate station.",
             "multi_hop", "Saxons Lode -> Mythe Bridge -> Haw Bridge.",
             ["graph:edge:UPSTREAM_OF:2032:2087",
              "graph:edge:UPSTREAM_OF:2087:2057"],
             ["saxons lode", "mythe bridge", "haw bridge"], multi_hop=True),
        item("severn-31", "Which flood warning areas are associated with the Worcester (Barbourne) station by name matching?",
             "multiple_evidence",
             "North Worcester, Hylton Road Worcester, and South Worcester areas.",
             ["graph:edge:ASSOCIATED_FLOOD_AREA:2642:031FWFSE430",
              "graph:edge:ASSOCIATED_FLOOD_AREA:2642:031FWFSE440",
              "graph:edge:ASSOCIATED_FLOOD_AREA:2642:031FWFSE450"],
             ["north worcester", "hylton road", "south worcester"],
             multi_hop=True),
        item("severn-32", "Which catchment are the Saxons Lode, Mythe Bridge and Haw Bridge stations located in, and which of them is furthest downstream?",
             "multi_hop", "All in Severn Vale; Haw Bridge is furthest downstream.",
             ["graph:edge:LOCATED_IN:2032:severn-vale",
              "graph:edge:LOCATED_IN:2087:severn-vale",
              "graph:edge:LOCATED_IN:2057:severn-vale",
              "graph:edge:UPSTREAM_OF:2087:2057"],
             ["severn vale", "haw bridge"], multi_hop=True),
        item("severn-33", "How many Flood Risk Areas does the Severn FRMP identify, and what are the main sources of flooding it names?",
             "factual",
             "10 Flood Risk Areas; fluvial, surface water and sewer flooding.",
             ["doc:ea-severn-frmp-2021-2027:3"],
             ["10 flood risk areas", "sewer flooding"]),
        item("severn-34", "What does the EA flood-monitoring API reference say about the service status and safety-critical use?",
             "factual",
             "Beta service, no service-level guarantee; not for safety-critical use.",
             ["doc:ea-flood-monitoring-api-reference:2"],
             ["beta service", "safety critical"]),
        item("severn-35", "Is there a flood warning in force for Bewdley right now?",
             "insufficient_evidence",
             "Insufficient evidence: live warnings in force are not archived in this corpus.",
             [], []),
        item("severn-36", "What will the peak River Severn level at Worcester be next month?",
             "insufficient_evidence",
             "Insufficient evidence: no forecast for next month is in the corpus.",
             [], []),
        item("severn-37", "What is the typical range of the River Wye station at Hereford?",
             "insufficient_evidence",
             "Insufficient evidence: this corpus covers the River Severn only; no Wye station at Hereford is included.",
             [], []),
        item("severn-38", "What was the River Severn level at Bewdley on 3 March 2019?",
             "insufficient_evidence",
             "Insufficient evidence: no 2019 Bewdley level observation is in the corpus.",
             [], []),
        item("severn-39", "What is the email address and phone number for the Bewdley station operator?",
             "insufficient_evidence",
             "Insufficient evidence: no operator contact details are in the corpus.",
             [], []),
        item("severn-40", "How many people were evacuated from Worcester during Storm Dennis?",
             "insufficient_evidence",
             "Insufficient evidence: the corpus documents Storm Dennis flooding but no Worcester evacuation count.",
             [], []),
    ]


def _write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def _write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    path.write_text(buffer.getvalue(), encoding="utf-8")


def build() -> dict:
    manifest = manifest_records()
    chunks = evidence_chunks()
    facts = structured_facts()
    seed = graph_seed()
    benchmark = benchmark_items()

    corpus = ROOT / "corpus"
    _write_json(corpus / "manifest.json", {
        "corpus": "River Severn, England — official flood corpus manifest",
        "snapshot_date": SNAPSHOT_DATE,
        "attribution": EA_ATTRIBUTION,
        "rights_policy": (
            "Metadata, URLs, sample hashes, short snippets and derived "
            "aggregates only. No full text or raw dataset rows are "
            "redistributed by default, even where a licence would permit "
            "it; see each document's rights field."),
        "documents": manifest,
    })
    _write_csv(corpus / "manifest.csv", manifest,
               ["id", "title", "publisher", "kind", "url", "published",
                "updated", "coverage_start", "coverage_end", "rights",
                "licence_url", "sample_sha256", "snippet_count", "retrieved",
                "full_text_redistributed"])
    with open(corpus / "evidence.jsonl", "w", encoding="utf-8") as handle:
        for chunk in chunks:
            handle.write(json.dumps(chunk, ensure_ascii=False) + "\n")
    with open(corpus / "structured_facts.jsonl", "w", encoding="utf-8") as handle:
        for fact in facts:
            handle.write(json.dumps(fact, ensure_ascii=False) + "\n")
    _write_json(corpus / "historic_flood_warnings_aggregates.json",
                historic_aggregates())
    _write_json(corpus / "benchmark.json", {
        "benchmark": "River Severn verified RAG benchmark",
        "snapshot_date": SNAPSHOT_DATE,
        "notes": (
            "Gold evidence ids resolve to corpus/evidence.jsonl (doc:*), "
            "corpus/structured_facts.jsonl (station:*/floodarea:*/"
            "warninglevel:*), or graph edge evidence (graph:edge:*) built "
            "from knowledge_graph/seed.json by rag.severn. Key phrases are "
            "normalized substrings an extractive answer must contain."),
        "items": benchmark,
    })

    graph_dir = ROOT / "knowledge_graph"
    _write_json(graph_dir / "seed.json", seed)
    node_rows = [{
        "key": n["key"], "label": n["label"],
        "id": next((str(v) for k, v in n["properties"].items()
                    if k.endswith("_id")), ""),
        "name": next((str(n["properties"][k]) for k in
                      ("station_name", "river_name", "location_name",
                       "flood_area_name", "event_name", "title",
                       "warning_level_name") if k in n["properties"]), ""),
        "evidence_ref": n["properties"].get("evidence_ref", ""),
    } for n in seed["nodes"]]
    _write_csv(graph_dir / "nodes.csv", node_rows,
               ["key", "label", "id", "name", "evidence_ref"])
    edge_rows = [{
        "rel_type": e["rel_type"], "start_key": e["start_key"],
        "end_key": e["end_key"],
        "derived": e["properties"].get("derived", False),
        "method": e["properties"].get("method",
                                       e["properties"].get("distance_method", "")),
        "distance_km": e["properties"].get("distance_km", ""),
        "source_id": e["provenance"]["source_id"],
        "source_timestamp": e["provenance"]["source_timestamp"],
        "evidence_ref": e["provenance"]["evidence_ref"],
        "ingestion_mode": e["provenance"]["ingestion_mode"],
    } for e in seed["edges"]]
    _write_csv(graph_dir / "edges.csv", edge_rows,
               ["rel_type", "start_key", "end_key", "derived", "method",
                "distance_km", "source_id", "source_timestamp",
                "evidence_ref", "ingestion_mode"])

    kinds: dict[str, int] = {}
    for doc in manifest:
        kinds[doc["kind"]] = kinds.get(doc["kind"], 0) + 1
    labels: dict[str, int] = {}
    for n in seed["nodes"]:
        labels[n["label"]] = labels.get(n["label"], 0) + 1
    rels: dict[str, int] = {}
    for e in seed["edges"]:
        rels[e["rel_type"]] = rels.get(e["rel_type"], 0) + 1
    summary = {
        "documents": len(manifest), "document_kinds": kinds,
        "evidence_chunks": len(chunks), "structured_facts": len(facts),
        "stations": len(STATIONS), "flood_areas": len(FLOOD_AREAS),
        "graph_nodes": len(seed["nodes"]), "graph_node_labels": labels,
        "graph_edges": len(seed["edges"]), "graph_relationships": rels,
        "benchmark_items": len(benchmark),
        "historic_global_messages":
            HISTORIC_SUMMARIES["global"]["messages"],
        "historic_severn_subset_messages":
            HISTORIC_SUMMARIES["severn_subset"]["messages"],
    }
    (corpus / "README.md").write_text(corpus_readme(summary), encoding="utf-8")
    return summary


def corpus_readme(summary: dict) -> str:
    return f"""# River Severn official corpus

Snapshot date: {SNAPSHOT_DATE}. Scope: River Severn, England — EA flood
warnings/areas/stations, recorded flood outlines metadata, and verified
EA / Met Office / Flood Forecasting Centre / FRMP reports.

{EA_ATTRIBUTION}

## Rights policy

Metadata, URLs, bounded-sample SHA-256 hashes, short snippets, and
derived aggregates only. **No full text or raw dataset rows are
redistributed by default**, even where the Open Government Licence
would permit reuse with attribution. Every document in
`manifest.json`/`manifest.csv` carries its own `rights` field;
documents without an explicit reuse licence in the sampled pages are
paraphrase-only. The Historic Flood Warnings ZIP (downloaded once to
/tmp for aggregate computation) and Recorded Flood Outlines geometries
are linked, not copied.

## Contents

| File | Contents |
|---|---|
| `manifest.json` / `manifest.csv` | {summary['documents']} official documents/datasets with publisher, dates, coverage, URL, rights, sample hash |
| `evidence.jsonl` | {summary['evidence_chunks']} short snippet chunks (`doc:*`) for vector retrieval |
| `structured_facts.jsonl` | {summary['structured_facts']} structured facts: {summary['stations']} EA stations, {summary['flood_areas']} flood areas, 3 warning levels, 3 Historic Flood Warnings aggregates |
| `historic_flood_warnings_aggregates.json` | Derived Historic Flood Warnings aggregates (July 2026 edition, OGL v3.0): schema, global and River Severn subset counts, per-area counts, severe/event windows; no raw rows |
| `benchmark.json` | {summary['benchmark_items']} verified questions with gold evidence ids and key phrases |
| `fetch_report.json` | only after `build_corpus.py --fetch`: bounded live-check results |

Graph seed derived from the same facts: `../knowledge_graph/seed.json`
({summary['graph_nodes']} nodes, {summary['graph_edges']} edges) with
`nodes.csv`/`edges.csv` views.

## Coverage notes and limitations

- Historic Flood Warnings: warnings since 26 January 2006. The landing
  page retrieved {SNAPSHOT_DATE} ran to the end of September 2026, but
  the ZIP served by the manifest download URL that day was the July
  2026 edition (documentation: to end June 2026; 85,993 message rows,
  31 January 2006 to 25 June 2026). Aggregates are for that edition
  only: 1,368 messages for 59 of the 64 current River Severn flood-area
  codes (26 severe, 1,029 warning, 313 alert including pre-2010 Flood
  Watch, 166 updates). Rows are messages, not distinct flood events;
  retired codes mean current-code counts understate earlier decades
  (July 2007 severe warnings sit under retired codes). DATE timezone
  is not stated in the dataset documentation.
- Recorded Flood Outlines: metadata/guidance only; no outline
  geometries or per-event Severn outline records are included.
- Stations: the nine named Severn stations verified via the EA
  flood-monitoring API (`search` + `riverName=River Severn`), with
  stage-scale typical ranges and max-on-record values. Live readings
  are not archived.
- Flood areas: all 64 EA areas with `riverOrSea` exactly
  "River Severn" from the EA API snapshot in
  `../data/sample/ea_severn_flood_areas.json`, with published county
  strings (some list several counties) and coordinates. Station-to-area
  association remains the curated name-matched subset for the nine
  stations (derived, labelled in the graph), not an EA-published link.
- Snippets are short paraphrases for retrieval, not document text;
  answers must cite the evidence id and link back to the official URL.

Regenerate offline (deterministic): `python3 scripts/build_corpus.py`.
Bounded live verification: `python3 scripts/build_corpus.py --fetch`.
"""


def fetch_checks() -> dict:
    """Bounded live checks: 64 KiB range samples + EA API metadata."""
    import urllib.parse
    import urllib.request

    def bounded(url: str, accept: str = "*/*") -> dict:
        request = urllib.request.Request(url, headers={
            "User-Agent": "stream-flood-rag-kg corpus metadata check",
            "Range": "bytes=0-65535", "Accept": accept})
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                body = response.read(65536)
                return {"url": url, "final_url": response.geturl(),
                        "status": response.status,
                        "content_type": response.headers.get("Content-Type"),
                        "sample_bytes": len(body),
                        "sample_sha256": hashlib.sha256(body).hexdigest()}
        except Exception as exc:  # recorded, not hidden
            return {"url": url, "error": repr(exc)}

    report = {"checked": SNAPSHOT_DATE,
              "documents": [bounded(doc["url"]) for doc in DOCUMENTS],
              "stations": [], "flood_areas": []}
    for st in STATIONS:
        query = urllib.parse.urlencode(
            {"search": st["label"].split(" (")[0], "riverName": "River Severn",
             "_limit": 5})
        result = bounded(f"{EA_API}/id/stations?{query}", "application/json")
        result["station_reference"] = st["station_reference"]
        report["stations"].append(result)
    for county in ("Shropshire", "Worcestershire", "Gloucestershire"):
        query = urllib.parse.urlencode({"county": county, "_limit": 5})
        result = bounded(f"{EA_API}/id/floodAreas?{query}", "application/json")
        result["county"] = county
        report["flood_areas"].append(result)
    _write_json(ROOT / "corpus" / "fetch_report.json", report)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true",
                        help="also run bounded live metadata checks")
    args = parser.parse_args()
    summary = build()
    print(json.dumps(summary, indent=2))
    if args.fetch:
        report = fetch_checks()
        ok = sum(1 for d in report["documents"] if "error" not in d)
        print(f"fetch checks: {ok}/{len(report['documents'])} documents OK; "
              "see corpus/fetch_report.json")


if __name__ == "__main__":
    main()
