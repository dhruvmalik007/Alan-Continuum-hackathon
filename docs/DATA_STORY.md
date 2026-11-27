# The data story — for the pitch, with sources

Every number here was queried from the live warehouse on **2026-11-27**, not typed
by hand. The SQL that produced it is in `qvoery_alan_hackathon/data-pipeline/`.

```sql
SELECT COUNTIF(has_full_funnel)                  AS departments_with_data,
       SUM(IF(has_full_funnel, population_80plus, 0)) AS pop_80plus,
       SUM(IF(has_full_funnel, in_institution, 0))    AS in_institution,
       SUM(IF(has_full_funnel, reachable_80plus, 0))  AS reachable_80plus
FROM `dev-extralabs.continuum_gold.reachable_population`
```

## The headline

| | |
|---|---|
| People aged 80+ in metropolitan France | **4,107,205** |
| Living in an institution | **590,907** (14.4%) |
| **Community-dwelling, living alone** | **1,435,853** (35.0% of 80+) |

**The number to put on a slide is 1.4 million.** That is the addressable
population for a voice product: people over 80, still at home, living alone, who
can plausibly hold a telephone conversation.

Not a market-size estimate. An addressable-population estimate, and the
distinction matters when a judge asks.

## How that number is built — and its two approximations

The funnel is a chain of stated exclusions, not one multiplication:

```
80+ population                    4,107,205   (INSEE RP, 2023)
  − institutionalised               590,907   (DREES: share of 75+ in institution)
  = community-dwelling            3,516,298
  × share living alone                  41%   (DREES: share of 75+ living alone)
  = reachable                      1,435,853
```

Two approximations, both deliberate and both stated:

1. **The exclusion rates are denominated in 75+, the headline in 80+.** The source
   publishes 75+ shares only. Applying them to an 80+ count assumes the share is
   age-invariant within 75+, which it is not — institutionalisation and living
   alone both rise with age. The estimate is therefore conservative-with-an-unknown
   direction, and the model carries a `has_full_funnel` flag so a consumer can gate
   on completeness rather than trusting a zero.

2. **The three published shares do not partition.** Institution + alone + other
   non-solo totals ~0.52 nationally, because DREES publishes no indicator for the
   ~48% living with a spouse. So `1 − share_alone` is "not living alone", which is
   what the funnel needs, and it is *not* the same as "living with others".

## The GIR trap — do not use these two numbers together

The warehouse holds `pa_part_benef_apa_dom_gir1_2`: the GIR 1–2 share **of
APA-at-home beneficiaries**, not of the 80+ population. Those are different
quantities — the first is conditioned on already receiving home care.

Multiplying it into the funnel would produce a confident number from no source.
It is carried as a separate, explicitly-conditioned column, and it bounds the
**opposite** direction: a high GIR 1–2 share means more of the home-care caseload
cannot hold a phone conversation, so it is evidence *against* reach.

**If a slide says "1.4M × GIR share", that slide is wrong.** Say 1.4M and stop.

## Regional distribution

Top six by reachable population, from the same query:

| region | 80+ | reachable | % |
|---|---|---|---|
| Île-de-France | 540,472 | **201,922** | 37.4% |
| Auvergne-Rhône-Alpes | 498,257 | 173,285 | 34.8% |
| Nouvelle-Aquitaine | 454,732 | 153,472 | 33.7% |
| Occitanie | 425,600 | 141,560 | 33.3% |
| Provence-Alpes-Côte d'Azur | 375,479 | 134,679 | 35.9% |
| Grand Est | 333,963 | 115,940 | 34.7% |

IdF and ARA together are ~26% of the addressable population — useful for a
"where would you launch" slide.

## A note on the decimals

INSEE's Melodi API returns **decimal estimates** (`Paris 80+: 107,457.31226`)
because the recensement is a sample survey and small-area figures are weighted
sums. That is the source's precision, not our arithmetic.

**Round before quoting.** "1,435,853" is defensible; "1,435,852.8" implies a
precision that does not exist and invites exactly the question you do not want.

## The three numbers for the pitch, ranked

1. **1.4 million** people 80+, at home, alone — the addressable population.
2. **14.4%** institutionalised — the rest are the ones a phone can reach.
3. **35%** of people 80+ are the reachable set — a third, not a niche.

Everything else is supporting detail. Three numbers is what an audience retains.

## What the ETL actually holds

For credibility if asked, and because it is unusual to have:

| layer | content |
|---|---|
| bronze | 15 sources declared; **5 landed** with real rows |
| silver | territory (35,095 COG rows), population, clean observations |
| gold | reachable population, audio-reachability band, regional rollup |

The gap between 15 declared and 5 landed is *honest*: DREES publishes several
datasets as XLSX attachments only, with zero API records. The pipeline detects
that and marks them, rather than reporting an empty success.

**Say "5 of 15, and here is why"** if a judge probes. It is a stronger answer
than a vague "we have lots of data".
