# Build guide

How the report was built in Power BI Desktop, step by step. Every step ends with a check against known numbers: the data contains deliberate errors, and `docs/injected_errors.md` is the answer key.

The finished queries and measures are in `AfterSales_KPI.SemanticModel/definition/` (TMDL). This guide explains the reasoning behind them.

## Goal

A KPI report for the after-sales network of a fictional car importer: 24 service dealers and one call centre.

| Table | Source | One row = | Role |
|---|---|---|---|
| ServiceVisits | `service_visits.csv` | one workshop visit | fact |
| Tickets | `tickets/tickets_YYYY-MM.csv` (22 monthly exports) | one call-centre ticket | fact |
| Dealers | `dealers.csv` | one dealer | dimension |
| Date | DAX calculated table | one day | dimension |
| SlaTargets | `sla_targets.csv` | one ticket category | lookup (targets per category) |
| KpiTargets | `kpi_targets.csv` | one KPI | lookup (target and amber threshold, no relationship) |

**Main rule: flag, don't delete.** Rows with a data-quality problem get a reason in a `dq_issue` column. Every KPI counts only rows where `dq_issue` is blank, and the flagged rows stay in the model so the Data Quality page can show what was caught.

---

## Step 0: Project setup

1. Save as **Power BI project (.pbip)**. Under **Options → Preview features**, enable **TMDL** (model as text files) and **PBIR** (report as text files), so Git shows readable diffs.
2. **Options → Current file:**
   - Regional settings: **English (United States)**. The CSVs use `.` as decimal separator and ISO dates.
   - Data Load: untick **Auto date/time** (a custom Date table is used) and **Autodetect new relationships** (the relationships are drawn by hand).
3. **Manage parameters → New:** `DataFolder` (Text) = path to `data\raw`, without a trailing backslash.

## Step 1: One base query for the folder

1. **Get data → Folder** → `data\raw` → **Transform Data** (not Combine).
2. In the `Source` step, replace the hard-coded path with the parameter: `= Folder.Files(DataFolder)`.
3. Rename it to **RawFiles** and untick **Enable load**. It is a staging query, so it doesn't load into the model.

`Folder.Files` also reads subfolders, so RawFiles lists all 26 files: 4 in `raw`, 22 in `raw\tickets`.

Every table starts with **right-click RawFiles → Reference**, followed by a filter on the file name or folder. If the data moves, only the parameter changes.

## Step 2: Single-file tables (Dealers, SlaTargets, KpiTargets, ServiceVisits)

For each one:

1. Reference RawFiles and filter **Name** = the file name, for example `dealers.csv`.
2. **Combine Files** on the Content column. Power BI creates a helper group: Sample File, Parameter, Transform File, Transform Sample File.
3. Set the column types (Date, Whole number, Decimal, Text).

### ServiceVisits: data-quality steps

1. **Flag first, then fix.** Add a Custom Column `dealer_id_was_lower`:
   ```
   [dealer_id] <> Text.Upper([dealer_id])
   ```
   Then **Transform → Format → UPPERCASE** on `dealer_id`. Fixing first would destroy the evidence.
2. Add a Custom Column `dq_issue`:
   ```
   if [parts_cost_try] < 0 then "negative parts cost"
   else if [closed_on] < [opened_on] then "closed before opened"
   else if [labour_hours] > 40 then "labour hours > 40"
   else if [csat_score] <> null and ([csat_score] < 1 or [csat_score] > 5) then "CSAT outside 1-5"
   else null
   ```
   This is a Custom Column, not the Conditional Column dialog, because most visits have no CSAT answer. In M, `null < 1` returns null and `if null` raises an error, so the `<> null` guard is needed.

**Check:** 120 / 50 / 25 / 60 rows per flag. `dealer_id_was_lower` = TRUE on 200 rows.

## Step 3: Tickets (22 monthly files)

1. Reference RawFiles and filter **Folder Path** ends with `\tickets\` and **Extension** = `.csv`: 22 files.
2. **Combine Files.** The first file (January 2025) becomes the sample.

### Schema drift: the March 2026 export

`tickets_2026-03.csv` calls the column `Kanal` instead of `channel`. The expand step only knows the sample file's columns, so every March row would get `channel` = null.

Fix in **Transform Sample File**: select the last step, click **fx**, enter:
```
= Table.RenameColumns(#"Promoted Headers", {{"Kanal", "channel"}}, MissingField.Ignore)
```
`MissingField.Ignore` renames the column if it exists and does nothing otherwise. Every file passes through this function, so March is fixed and the other 21 files are unchanged.

**Check:** filter `created_at` to March 2026. `channel` has no nulls.

### Types and lineage

- Set the types: `created_at`, `resolved_at` Date/Time; `first_response_min` Decimal; `csat_score` Whole number; the rest Text.
- Keep `Source.Name` as **`source_file`**: it records which export each row came from.

### Duplicate flag (Group By + index)

1. **Transform → Group By:** group by `ticket_id`, operation **All Rows**, column `rows`.
2. **Add Column → Custom Column** `numbered`:
   ```
   Table.AddIndexColumn([rows], "copy_no", 1, 1)
   ```
   This numbers the copies of each ticket 1, 2, …
3. Remove `rows`, then expand `numbered` (untick `ticket_id` and the prefix).
4. Set the types again: expanding turns every column into *any*.

`copy_no` = 1 is the original, and anything above 1 is a duplicate.

### Unknown dealer (Merge instead of code)

1. **Merge Queries:** Tickets.`dealer_id` with Dealers.`dealer_id`, **Left Outer**.
2. Expand only `dealer_id` and rename it `dealer_found`.

A ticket with a `dealer_id` but no `dealer_found` refers to a dealer that doesn't exist. About 15 % of tickets have no dealer on purpose (general enquiries), so an empty dealer_id is not an error.

### dq_issue

```
if [copy_no] > 1 then "duplicate row"
else if [resolved_at] <> null and [resolved_at] < [created_at] then "resolved before created"
else if [first_response_min] < 0 then "negative first response"
else if [dealer_id] <> "" and [dealer_found] = null then "unknown dealer_id"
else null
```

Remove `dealer_found` and set `dq_issue` to Text. Open tickets have no `resolved_at`, which is why the second line has a null guard.

### Date columns for the relationships

A relationship only matches identical values: `31.10.2026 14:23` never matches the Date table's `31.10.2026`.

- `created_at` → **Add Column → Date → Date Only** → `created_date`;
- `created_at` → **Add Column → Time → Hour** → `created_hour` (for the time-of-day chart);
- `resolved_at` → **Date Only** → `resolved_date`.

`created_at` and `resolved_at` stay in the table because the resolution time is calculated from them.

**Check:** with **Column profiling based on entire data set** (status bar, bottom left; the default only looks at 1,000 rows), `dq_issue` shows 400 duplicate, 40 resolved before created, 30 negative first response, 150 unknown dealer_id.

## Step 4: Schema check

Reference RawFiles, filter to the ticket files as in Step 3, then add a Custom Column `columns`:
```
Text.Combine(Table.ColumnNames(Table.PromoteHeaders(Csv.Document([Content]))), ", ")
```
Then **Group By** `columns` with **Count Rows**.

**Result:** two rows, 21 files with `channel` and 1 with `Kanal`. When a source system renames a column again, a third row appears here.

## Step 5: Date table (DAX)

**Modeling → New table:**
```dax
Date =
VAR StartDate = DATE ( YEAR ( MIN ( ServiceVisits[opened_on] ) ), 1, 1 )
VAR EndDate = DATE ( YEAR ( MAX ( Tickets[resolved_at] ) ), 12, 31 )
RETURN
ADDCOLUMNS (
    CALENDAR ( StartDate, EndDate ),
    "Year", YEAR ( [Date] ),
    "Quarter", "Q" & QUARTER ( [Date] ),
    "Month No", MONTH ( [Date] ),
    "Month", FORMAT ( [Date], "MMM" ),
    "Year Month", FORMAT ( [Date], "YYYY-MM" ),
    "Weekday No", WEEKDAY ( [Date], 2 ),
    "Weekday", FORMAT ( [Date], "ddd" ),
    "Is Weekend", WEEKDAY ( [Date], 2 ) > 5,
    "Has Data", [Date] <= MAX ( Tickets[created_date] )
)
```

Why it's built this way:
- **Full calendar years:** time-intelligence functions need complete years.
- **`CALENDAR` with explicit bounds instead of `CALENDARAUTO`:** CALENDARAUTO scans every date column in the model, including `Dealers[opened_on]`, and would start years too early.
- **`WEEKDAY(..., 2)`:** the week starts on Monday.
- **`Has Data`:** the data ends on 31.10.2026, so November and December can be hidden in charts.
- **Variable names:** `FirstDate` and `LastDate` can't be used, because `FIRSTDATE()` and `LASTDATE()` are DAX functions (names are case-insensitive).

Then:
- **Mark as date table** on `Date[Date]`;
- **Sort by column:** Month → Month No, Weekday → Weekday No.

## Step 6: Relationships

| From (1) | To (*) | Active |
|---|---|---|
| `Date[Date]` | `ServiceVisits[opened_on]` | yes |
| `Date[Date]` | `Tickets[created_date]` | yes |
| `Date[Date]` | `Tickets[resolved_date]` | **no**, used through `USERELATIONSHIP` |
| `Dealers[dealer_id]` | `ServiceVisits[dealer_id]` | yes |
| `Dealers[dealer_id]` | `Tickets[dealer_id]` | yes |
| `SlaTargets[category]` | `Tickets[category]` | yes |

- **Cross-filter direction:** single everywhere.
- **KpiTargets:** no relationship; measures read it directly.
- **Unknown dealer ids** (e.g. `IST-99`) fall into the "(Blank)" dealer and are excluded from the KPIs by `dq_issue`.

## Step 7: Measures

Two patterns cover every measure:

- **Simple conditions:** `CALCULATE ( aggregation, column condition, … )`. Filters go after a comma, not combined with `&&`.
- **Row-by-row conditions** (compare two columns, calculate per row, look up a value with `RELATED`): `COUNTROWS ( FILTER ( table, condition && condition ) )`.
  - **Inside the iterator:** columns.
  - **Outside it:** measures.

| Measure | Logic | Expected |
|---|---|---|
| clean tickets | rows with blank `dq_issue` | 84,250 |
| tickets flagged | rows with a `dq_issue` | 620 |
| First Response SLA % | `first_response_min <= RELATED(SlaTargets[first_response_target_min])` ÷ clean tickets | 76.8 % |
| Resolution SLA % | `(resolved_at - created_at) * 24 <= RELATED(SlaTargets[resolution_target_hours])`. DAX returns the difference in days, the target is in hours. ÷ clean **resolved** tickets (open tickets have no resolution time yet) | 82.9 % |
| Call Centre CSAT | `AVERAGE(csat_score)` on clean rows. AVERAGE skips blanks, so unanswered surveys don't count as 0 | 4.20 |
| Tickets resolved (by resolve date) | same count with `USERELATIONSHIP('Date'[Date], Tickets[resolved_date])` and status resolved | 84,114 total |
| service visits | clean visits | 105,468 |
| Service CSAT | as Call Centre CSAT, on ServiceVisits | 3.78 |
| On-time Delivery % | `closed_on - opened_on <= promised_days` ÷ clean visits | 88.0 % |
| 30-day Comeback % | `SUM(comeback_30d)` (1/0 flag, so the sum is the count) ÷ clean visits | 5.1 % |

The expected values were calculated independently from the raw CSVs with Python, applying the same rules.

**First findings:** Service CSAT (3.78, target 4.3) and Comeback % (5.1 %, red above 4.5 %) are red. In the monthly view of resolved tickets, the September–October 2025 recall shows as a jump to about 4,800 a month.

---

## Next

- KPI status measures against KpiTargets (green / amber / red);
- report pages: Overview, Dealer performance, Call centre, Demand & trends, Data quality.

## Known clean-ups

- **Single-file tables:** Dealers, SlaTargets, KpiTargets and ServiceVisits use Combine Files although each is one file. Opening the Binary directly would remove 16 helper queries.
- **Measures:**
  - move them to a dedicated `_Measures` table;
  - give them display names;
  - simplify `FILTER` inside `CALCULATE` where the conditions are plain column filters.
- **Leftover Tickets columns:** a column named `Date` (left over from the first Date Only step) and `resolved_hour` are no longer needed.
- **Missing column types:** `dq_issue` and `dealer_id_was_lower` in ServiceVisits have no type (*any*).
- **SchemaCheck:** the query `RawFiles (2)` should be renamed SchemaCheck.
