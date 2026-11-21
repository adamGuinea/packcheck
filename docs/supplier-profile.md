# Supplier profile: Isaac Valley Hydraulics Pty Ltd

> **SAMPLE – fictional company.** Isaac Valley Hydraulics does not exist. Every name, number, site and address below is invented. Any resemblance to a real business or person is unintended.

Every document in the synthetic pack (`data/synthetic/`) must agree with this page: names, roles, tickets, numbers and dates. This is the **clean baseline**. The seeded defects (#7) are deliberate departures from it, recorded in `eval/defects.csv`.

This file lives in `docs/`, not `data/synthetic/`, so it is never ingested as part of the pack.

## Company

| Field | Value |
| --- | --- |
| Legal name | Isaac Valley Hydraulics Pty Ltd |
| Trading name | IVH Hydraulics |
| ABN | 00 000 000 017 (SAMPLE) |
| ACN | 000 000 017 (SAMPLE) |
| Founded | 2011, by the current owner |
| Staff | 60: 48 field and workshop, 7 supervision and management, 5 office |
| Head office and workshop | Unit 4, 18 Sample Street, Moranbah QLD 4744 |
| Phone | 07 5550 1234 (ACMA fictional range) |
| Email domain | ivh.example.com |
| Management system | Safety management system aligned to ISO 45001, not certified |

## What it does

Hydraulics and mobile plant maintenance for open-cut coal mines in the Bowen Basin.

- Hydraulic cylinder, pump and motor overhauls in the Moranbah workshop
- Field hose replacement from two mobile hose trucks
- Field service on excavators, dozers, haul trucks and water carts
- Component change-outs and hydraulic system flushing
- Field welding and line boring
- Hydraulic tank and reservoir inspection and cleaning (confined space work)

## Sites worked

All fictional. Each site's principal runs its own induction and permit system.

| Site | Principal | Type | Work done |
| --- | --- | --- | --- |
| Mount Varro Mine | Varro Coal Pty Ltd | Open-cut coal | Field service contract, 2 crews on 7/7 roster |
| Ironbark Creek Mine | Ironbark Creek Mining Pty Ltd | Open-cut coal | Hose truck call-outs, shutdown support |
| Tindal Downs Mine | Tindal Resources Ltd | Open-cut coal | Cylinder overhauls (workshop), occasional field work |

**The prequal being checked:** IVH is applying to become a supplier to Queensland Hydro, using its Safety and Environment Prequalification guide (HS-GUI-001). MinRes's supplier health and safety requirements are the second principal document.

## Fleet and plant

| Item | Count | Notes |
| --- | --- | --- |
| Field service utes | 8 | Fitted with mine-spec lights, flags and two-way radio |
| Mobile hose trucks | 2 | Hose crimping and test equipment on board |
| Crane truck | 1 | Vehicle loading crane, 15 metre-tonnes: needs a VC high-risk work licence |
| Workshop overhead crane | 1 | 5 t, pendant-controlled |
| Forklift | 1 | Workshop only |

## Org chart

```
Owner and Managing Director: Darren Kowalczyk
├── Operations Manager: Priya Raman
│   ├── Field Supervisor (Mount Varro, A crew): Luke Brennan
│   ├── Field Supervisor (Mount Varro, B crew): Hemi Walker
│   ├── Field Supervisor (Ironbark Creek and hose trucks): Josh Albrecht
│   └── Workshop Manager: Tomasz Nowak
├── HSE Coordinator: Rachel Okafor
└── Office Manager (payroll, admin, insurance): Karen Doyle
```

| Person | Role | Signs off |
| --- | --- | --- |
| Darren Kowalczyk | Owner and Managing Director | Safety management plan, HSE policy, insurance renewals |
| Priya Raman | Operations Manager | Procedures, training matrix approval |
| Rachel Okafor | HSE Coordinator | SWMS and JHA reviews, incident investigations, toolbox talks |
| Karen Doyle | Office Manager | Holds certificates of currency and licence copies |

## Named workers

Fifteen of the 48 field and workshop staff are named. They are the people who show up in SWMS sign-off sheets, the training matrix, toolbox talk attendance and incident reports. The rest of the workforce appears only as head counts.

| ID | Name | Role | Crew / base |
| --- | --- | --- | --- |
| W01 | Luke Brennan | Field Supervisor, hydraulic fitter | Mount Varro A |
| W02 | Hemi Walker | Field Supervisor, diesel fitter | Mount Varro B |
| W03 | Josh Albrecht | Field Supervisor, hydraulic fitter | Ironbark Creek |
| W04 | Ben Sorensen | Hydraulic fitter | Mount Varro A |
| W05 | Aisha Rahman | Hydraulic fitter | Mount Varro A |
| W06 | Craig Mulholland | Diesel fitter (heavy plant) | Mount Varro B |
| W07 | Nguyen Van Thanh | Diesel fitter (heavy plant) | Mount Varro B |
| W08 | Ryan Teague | Boilermaker and welder | Mount Varro A |
| W09 | Sophie Lindqvist | Auto electrician | Mount Varro B |
| W10 | Matt O'Halloran | Hose technician | Hose truck 1 |
| W11 | Jared Pike | Hose technician | Hose truck 2 |
| W12 | Daniel Esposito | Crane truck operator, rigger | Ironbark Creek |
| W13 | Kaylee Barnes | Trades assistant | Mount Varro A |
| W14 | Tomasz Nowak | Workshop Manager, fitter and machinist | Moranbah workshop |
| W15 | Liam Fraser | Third-year apprentice hydraulic fitter | Moranbah workshop |

### Baseline tickets and competencies

The baseline everyone is ticketed for: Queensland coal mining generic induction (Standard 11), current site inductions for their crew's sites, and a current driver's licence. The table shows what varies by person.

| ID | Name | Working at heights | Confined space entry | Gas test atmospheres | Isolation (personal lock) | High-risk work licence | First aid (HLTAID011) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| W01 | Luke Brennan | Yes | Yes | Yes | Yes | — | Yes |
| W02 | Hemi Walker | Yes | — | — | Yes | — | Yes |
| W03 | Josh Albrecht | Yes | — | — | Yes | — | Yes |
| W04 | Ben Sorensen | Yes | Yes | Yes | Yes | — | — |
| W05 | Aisha Rahman | Yes | Yes | Yes | Yes | — | — |
| W06 | Craig Mulholland | Yes | — | — | Yes | — | — |
| W07 | Nguyen Van Thanh | Yes | — | — | Yes | — | — |
| W08 | Ryan Teague | Yes | Yes | — | Yes | — | — |
| W09 | Sophie Lindqvist | Yes | — | — | Yes | — | Yes |
| W10 | Matt O'Halloran | — | — | — | Yes | — | — |
| W11 | Jared Pike | — | — | — | Yes | — | — |
| W12 | Daniel Esposito | Yes | — | — | Yes | VC, DG, RB | — |
| W13 | Kaylee Barnes | Yes | Yes | — | Yes | — | — |
| W14 | Tomasz Nowak | — | — | — | Yes | LF | Yes |
| W15 | Liam Fraser | — | — | — | Yes | — | — |

The Mount Varro A crew (W01, W04, W05, W08, W13) is the confined space crew for hydraulic tank work. That's why the training matrix shows confined space work, which the missing confined space SWMS defect depends on.

High-risk work licence classes: VC vehicle loading crane, DG dogging, RB basic rigging, LF forklift.

## Fake number formats

Every identifier uses an obviously fake format, so nothing can be mistaken for, or collide with, a real one.

| Identifier | Format | Example |
| --- | --- | --- |
| ABN / ACN | Leading `00` plus "(SAMPLE)" | 00 000 000 017 (SAMPLE) |
| Document number | `IVH-<area>-<type>-<nnn>` | IVH-HSE-PLN-001 (safety management plan) |
| Document revision | `Rev <letter>` plus issue date | Rev B, issued 2026-03-02 |
| Public liability policy | `SAMPLE-PL-<yyyy>-<nnnnn>` | SAMPLE-PL-2026-00417 |
| WorkCover policy | `SAMPLE-WC-<nnnnnnn>` | SAMPLE-WC-0012345 |
| Motor vehicle and plant policy | `SAMPLE-MV-<yyyy>-<nnnnn>` | SAMPLE-MV-2026-00981 |
| High-risk work licence | `SAMPLE-HRW-<nnnnnn>` | SAMPLE-HRW-004512 |
| Training certificate | `SAMPLE-RTO-<nnnn>-<nnnnn>` | SAMPLE-RTO-0042-10077 |
| Worker ID | `W<nn>` | W04 |
| Insurer | Fictional | Sample Mutual Insurance Ltd |

Document type codes for the register: `PLN` plan, `POL` policy, `PRO` procedure, `SWMS` safe work method statement, `JHA` job hazard analysis, `REG` register, `FRM` form, `CERT` certificate.

## Marking

- Every page of every document carries the footer **SAMPLE – fictional company**.
- Generated documents also carry it in the document properties (author, title or keywords), so it survives conversion to PDF.
- For scans and phone photos, the footer must be visible in the image.
