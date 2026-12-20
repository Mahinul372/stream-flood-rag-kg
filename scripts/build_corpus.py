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
for retrieval, not reproductions of the documents.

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
            "Updated quarterly; Approval for Access product AfA435."
        ),
        "rights": "Open Government Licence (dataset metadata use constraint); attribution: Environment Agency copyright and/or database right 2026. Metadata/snippets only in this corpus; the ZIP itself is not redistributed here.",
        "licence_url": OGL_URL,
        "sample_sha256": "ce1cf475f90dbdfd639d9a1e9e28e38b27e7c7a5e67ec80fb005e8113b4f5d22",
        "snippets": [
            "Historic Flood Warnings (EA product AfA435) lists Severe Flood Warnings, Flood Warnings and Flood Alerts issued since the flood warning system went live on 26 January 2006; the retrieved landing page ran to the end of September 2026 and is updated quarterly.",
            "The EA uses three flood warning codes: Severe Flood Warning means severe flooding and danger to life; Flood Warning means flooding is expected and immediate action is required; Flood Alert means flooding is possible and people should be prepared.",
            "Historic Flood Warnings covers warnings issued by the Environment Agency for flooding from rivers and the sea, and for a limited number of locations groundwater flooding; the 'warning no longer in force' value is not present in the historic data.",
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

# EA flood areas snapshot (county queries Shropshire/Worcestershire/
# Gloucestershire, riverOrSea contains River Severn), subset associated
# with the nine stations / named towns.  Association is name/town
# matching (derived), not an EA-published station link.
FLOOD_AREAS = [
    # code, label, county, associated station refs
    ("031FWFSE190", "River Severn at Shrawardine, Montford Bridge and Mytton", "Shropshire", ["2005"]),
    ("031FWFSE200", "River Severn at Shrewsbury", "Shropshire", ["2077"]),
    ("031FWFSE210", "River Severn at Frankwell, Shrewsbury", "Shropshire", ["2077"]),
    ("031FWFSE240", "River Severn at Buildwas", "Shropshire", ["2134"]),
    ("031FWFSE290", "River Severn at Bridgnorth", "Shropshire", ["2180"]),
    ("031FWFSE300", "River Severn at Wellmeadow Estate, Bridgnorth", "Shropshire", ["2180"]),
    ("031FWFSE340", "River Severn at Northwood, Bewdley", "Worcestershire", ["2001"]),
    ("031FWFSE350", "River Severn at Bewdley, Blackstone and Stourport", "Worcestershire", ["2001"]),
    ("031FWFSE360", "River Severn at Severnside, Bewdley", "Worcestershire", ["2001"]),
    ("031FWFSE370", "River Severn at Wribbenhall, Bewdley", "Worcestershire", ["2001"]),
    ("031FWFSE430", "River Severn in North Worcester", "Worcestershire", ["2642"]),
    ("031FWFSE440", "River Severn at Hylton Road, Worcester", "Worcestershire", ["2642"]),
    ("031FWFSE450", "River Severn in South Worcester", "Worcestershire", ["2642"]),
    ("031FWFSE480", "R Severn - Hanley Castle, Rectory Rd & Saxons Lode", "Worcestershire", ["2032"]),
    ("031FWFSE530", "River Severn at Chaceley and Haw Bridge", "Gloucestershire", ["2057"]),
    ("031FWFSE545", "River Severn at Deerhurst", "Gloucestershire", ["2057"]),
    ("031FWFSE550", "River Severn at Apperley and The Leigh", "Gloucestershire", ["2057"]),
]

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
    for code, label, county, _refs in FLOOD_AREAS:
        facts.append({
            "evidence_id": f"floodarea:{code}",
            "kind": "flood_area",
            "title": label,
            "source": "Environment Agency flood-monitoring API",
            "date": SNAPSHOT_DATE,
            "url": flood_area_uri(code),
            "station_id": None,
            "fields": {"flood_area_id": code, "county": county,
                       "river_or_sea": "River Severn", "ea_area": "West Midlands"},
            "text": (
                f"EA flood area {code} '{label}' is in {county}, river or sea "
                f"River Severn, EA area West Midlands."
            ),
        })
    for level_id, name, meaning in WARNING_LEVELS:
        facts.append({
            "evidence_id": f"warninglevel:{level_id}",
            "kind": "warning_level",
            "title": name,
            "source": "Environment Agency Historic Flood Warnings metadata",
            "date": "2026-11-06",
            "url": DOCUMENTS[0]["url"],
            "station_id": None,
            "fields": {"warning_level": name, "meaning": meaning},
            "text": f"EA flood warning code {name}: {meaning}",
        })
    return facts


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
                  "Gloucestershire": "location:gloucestershire"}
    for code, label, county, refs in FLOOD_AREAS:
        key = f"floodarea:{code}"
        node(key, "FloodArea", {
            "flood_area_id": code, "flood_area_name": label,
            "county": county, "river_or_sea": "River Severn",
            "ea_area_name": "West Midlands",
            "evidence_ref": f"floodarea:{code}",
        })
        edge("AREA_ON_RIVER", key, "river:severn", "ea-flood-monitoring-api",
             f"{SNAPSHOT_DATE}T00:00:00+00:00", flood_area_uri(code))
        edge("LOCATED_IN", key, county_key[county], "ea-flood-monitoring-api",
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
    for event_id, name, start, end, evidence_ref, doc_ids, station_refs in EVENTS:
        node(f"event:{event_id}", "FloodEvent", {
            "event_id": event_id, "event_name": name,
            "started_at": start, "ended_at": end,
            "evidence_ref": evidence_ref,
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
    for level_id, name, meaning in WARNING_LEVELS:
        node(f"warninglevel:{level_id}", "WarningLevel", {
            "warning_level_id": level_id, "warning_level_name": name,
            "meaning": meaning, "evidence_ref": f"warninglevel:{level_id}",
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
            "Metadata, URLs, sample hashes and short snippets only. No full "
            "text is redistributed by default, even where a licence would "
            "permit it; see each document's rights field."),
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

Metadata, URLs, bounded-sample SHA-256 hashes, and short snippets only.
**No full text is redistributed by default**, even where the Open
Government Licence would permit reuse with attribution. Every document
in `manifest.json`/`manifest.csv` carries its own `rights` field;
documents without an explicit reuse licence in the sampled pages are
paraphrase-only. The Historic Flood Warnings ZIP and Recorded Flood
Outlines geometries are linked, not copied.

## Contents

| File | Contents |
|---|---|
| `manifest.json` / `manifest.csv` | {summary['documents']} official documents/datasets with publisher, dates, coverage, URL, rights, sample hash |
| `evidence.jsonl` | {summary['evidence_chunks']} short snippet chunks (`doc:*`) for vector retrieval |
| `structured_facts.jsonl` | {summary['structured_facts']} structured facts: {summary['stations']} EA stations, {summary['flood_areas']} flood areas, 3 warning levels |
| `benchmark.json` | {summary['benchmark_items']} verified questions with gold evidence ids and key phrases |
| `fetch_report.json` | only after `build_corpus.py --fetch`: bounded live-check results |

Graph seed derived from the same facts: `../knowledge_graph/seed.json`
({summary['graph_nodes']} nodes, {summary['graph_edges']} edges) with
`nodes.csv`/`edges.csv` views.

## Coverage notes and limitations

- Historic Flood Warnings: warnings since 26 January 2006; the landing
  page retrieved {SNAPSHOT_DATE} ran to the end of September 2026
  (quarterly updates; an earlier snapshot ran to June 2026). The ZIP was
  not downloaded, so no per-warning Severn counts are claimed here.
- Recorded Flood Outlines: metadata/guidance only; no outline
  geometries or per-event Severn outline records are included.
- Stations: the nine named Severn stations verified via the EA
  flood-monitoring API (`search` + `riverName=River Severn`), with
  stage-scale typical ranges and max-on-record values. Live readings
  are not archived.
- Flood areas: a name-matched subset for the nine stations from EA API
  county queries; station-to-area association is derived (labelled in
  the graph), not an EA-published link.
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
