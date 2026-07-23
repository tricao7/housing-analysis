"""Static US state name / USPS abbreviation / FIPS lookup.

Zillow's State-level export gives only full state names (no abbreviation or FIPS code), and
its County/Metro exports carry an abbreviation but no FIPS. Census ACS geography keys on
2-digit state FIPS. This table is the one static crosswalk everything else joins through.
Source: US Census Bureau state FIPS reference (stable, does not change).
"""

# name -> (usps_abbreviation, fips_code)
US_STATES: dict[str, tuple[str, str]] = {
    "Alabama": ("AL", "01"),
    "Alaska": ("AK", "02"),
    "Arizona": ("AZ", "04"),
    "Arkansas": ("AR", "05"),
    "California": ("CA", "06"),
    "Colorado": ("CO", "08"),
    "Connecticut": ("CT", "09"),
    "Delaware": ("DE", "10"),
    "District of Columbia": ("DC", "11"),
    "Florida": ("FL", "12"),
    "Georgia": ("GA", "13"),
    "Hawaii": ("HI", "15"),
    "Idaho": ("ID", "16"),
    "Illinois": ("IL", "17"),
    "Indiana": ("IN", "18"),
    "Iowa": ("IA", "19"),
    "Kansas": ("KS", "20"),
    "Kentucky": ("KY", "21"),
    "Louisiana": ("LA", "22"),
    "Maine": ("ME", "23"),
    "Maryland": ("MD", "24"),
    "Massachusetts": ("MA", "25"),
    "Michigan": ("MI", "26"),
    "Minnesota": ("MN", "27"),
    "Mississippi": ("MS", "28"),
    "Missouri": ("MO", "29"),
    "Montana": ("MT", "30"),
    "Nebraska": ("NE", "31"),
    "Nevada": ("NV", "32"),
    "New Hampshire": ("NH", "33"),
    "New Jersey": ("NJ", "34"),
    "New Mexico": ("NM", "35"),
    "New York": ("NY", "36"),
    "North Carolina": ("NC", "37"),
    "North Dakota": ("ND", "38"),
    "Ohio": ("OH", "39"),
    "Oklahoma": ("OK", "40"),
    "Oregon": ("OR", "41"),
    "Pennsylvania": ("PA", "42"),
    "Rhode Island": ("RI", "44"),
    "South Carolina": ("SC", "45"),
    "South Dakota": ("SD", "46"),
    "Tennessee": ("TN", "47"),
    "Texas": ("TX", "48"),
    "Utah": ("UT", "49"),
    "Vermont": ("VT", "50"),
    "Virginia": ("VA", "51"),
    "Washington": ("WA", "53"),
    "West Virginia": ("WV", "54"),
    "Wisconsin": ("WI", "55"),
    "Wyoming": ("WY", "56"),
    "Puerto Rico": ("PR", "72"),
}

# Reverse lookup: USPS abbreviation -> 2-digit FIPS. Used to backfill state_fips on
# County/Metro regions, which carry an abbreviation but not a FIPS code.
FIPS_BY_ABBR: dict[str, str] = {abbr: fips for abbr, fips in US_STATES.values()}
