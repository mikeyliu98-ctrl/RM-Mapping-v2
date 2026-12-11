# FAO Global Roadmap Action Matching Criteria v2.8

Bundled matching criteria used by the v2.0 workflow.

**Original JSON SHA-256** `7abee1671459697da789a48bb76b192a19ad9c8193734ad651d55831caf69a31`

## Contents

129 actions across 10 domains.

- [Shared matching rules](#shared-matching-rules)
- [Data](#data) (12)
- [Livestock](#livestock) (10)
- [Fisheries and Aquaculture](#fisheries-and-aquaculture) (10)
- [Crops](#crops) (14)
- [Enabling Healthy Diets for All](#enabling-healthy-diets-for-all) (11)
- [Forests and Wetlands](#forests-and-wetlands) (14)
- [Soil and Water](#soil-and-water) (15)
- [Food Loss and Waste](#food-loss-and-waste) (10)
- [Clean Energy](#clean-energy) (18)
- [Inclusive Policies](#inclusive-policies) (15)

## Shared matching rules

These rules apply to all 129 actions. Each action lists the additional matching settings from its JSON entry.

### Minimum match rule

First confirm a valid policy action or measurable target from the complete contextual evidence unit. For a policy action, the intervention must be explicit and the evidence unit must establish the core object, at least one qualifying intervention pathway, and its corresponding outcome. For a policy target, the measured object and intended outcome must directly correspond; a separate implementation verb is not required. Context may establish a governing qualifier, non-defining actor, scale, mechanism, or outcome only when it clearly controls the cited commitment. All mandatory qualifiers and mandatory scales must match, no disqualifier may apply, and no materially stronger Action may exist. Test specific Actions before the applicable domain Other Action.

### Low alignment rule

Low may be used only for a direct, limited-scope implementation of a listed pathway for the same core object and outcome direction. A non-defining detail may be less complete, but no mandatory qualifier or defining scale may be missing. Retrieval failure, unresolved context, keyword overlap, thematic relevance, a wrong object or outcome, and an unsupported intervention result in EXCLUDE or unresolved review, not Low.

### Shared matching logic

| Setting | Value |
| --- | --- |
| `require_valid_policy_action_or_target` | `true` |
| `require_explicit_intervention_for_policy_actions` | `true` |
| `allow_standalone_official_numeric_target` | `true` |
| `require_object_match` | `true` |
| `require_outcome_match` | `true` |
| `require_actor_match_when_defining` | `true` |
| `require_scale_match_when_mandatory` | `true` |
| `require_mechanism_match_when_defining` | `true` |
| `require_all_mandatory_qualifiers` | `true` |
| `topic_only_is_insufficient` | `true` |
| `stronger_action_check_required` | `true` |
| `low_is_not_uncertainty_bucket` | `true` |
| `human_review_rows_are_excluded` | `true` |
| `interventions_are_alternative_pathways` | `true` |
| `require_one_qualifying_intervention_pathway` | `true` |
| `allow_coherent_evidence_package` | `true` |
| `allow_context_supported_corresponding_outcome` | `true` |
| `allow_context_supported_actor_scale_mechanism_when_not_defining` | `true` |
| `context_retrieval_before_incomplete_rejection` | `true` |
| `disqualifier_is_exclusion` | `true` |
| `separate_candidate_validity_from_roadmap_mapping` | `true` |
| `use_complete_contextual_evidence_unit` | `true` |
| `allow_structurally_controlling_context` | `true` |
| `headings_tables_matrices_footnotes_may_control_meaning` | `true` |
| `prohibit_distant_thematic_context` | `true` |
| `require_exact_source_identification` | `true` |
| `require_locator_reconciliation` | `true` |
| `require_systematic_evidence_retrieval` | `true` |
| `require_native_extraction_and_ocr_when_applicable` | `true` |
| `require_manual_page_window_when_automated_retrieval_inconclusive` | `true` |
| `prohibit_unrelated_fuzzy_evidence` | `true` |
| `projections_are_not_targets_unless_adopted` | `true` |
| `test_all_potentially_applicable_specific_actions_in_domain` | `true` |
| `test_domain_other_after_specific_actions` | `true` |
| `other_is_not_uncertainty_bucket` | `true` |
| `wrong_specific_mapping_does_not_invalidate_candidate` | `true` |
| `preserve_same_human_label_during_repair` | `true` |
| `prohibit_repair_by_substitution` | `true` |
| `deletion_requires_documented_manual_source_review` | `true` |
| `source_unavailable_is_purple_and_retained_in_validation` | `true` |
| `require_pdf_and_printed_page_locator` | `true` |
| `canonical_locator_format` | `"PDF p. {pdf_page} (printed p. {printed_page}), §{subsection}"` |
| `canonical_locator_range_format` | `"PDF pp. {pdf_start}–{pdf_end} (printed pp. {printed_start}–{printed_end}), §{subsection}"` |
| `printed_page_not_shown_literal` | `"printed page not shown"` |
| `verify_locators_from_rendered_page` | `true` |
| `extracted_text_bookmarks_contents_and_metadata_are_locator_aids_only` | `true` |
| `use_first_qualifying_occurrence_when_repeated` | `true` |
| `first_occurrence_must_independently_support_complete_evidence_unit` | `true` |
| `exclude_non_substantive_repeated_appearances` | `true` |
| `prohibit_estimated_page_numbers` | `true` |
| `unresolved_locator_requires_manual_reconciliation` | `true` |
| `require_consistent_canonical_locator_across_audit_fields` | `true` |

## Data

[0A](#0a) · [0B](#0b) · [0C](#0c) · [0D](#0d) · [0E](#0e) · [0F](#0f) · [0G](#0g) · [0H](#0h) · [0I](#0i) · [0J](#0j) · [0K](#0k) · [0L](#0l)

### 0A

**Improve emissions measurement at the farm and project level**

- **Scale requirement** · `mandatory`
- **Domain Other action** · `false`

#### Full description

Even when useful tools exist - such as FAO’s EX-ACT carbon accounting solution or GLEAM for livestock - one of the main challenges in measuring and tracking emissions from AFOLU is the lack of systematic data at appropriate spatial and temporal scales. Many countries still rely on default emission factors and activity data from the IPCC guidelines, which may not reflect actual conditions and practices. Despite the use of scientific evidence and algorithms, gaining farmers’ support for applying GHG calculators remains difficult. This highlights the broader complexity of driving changes in farm management practices.

#### Required object

- emissions measurement at the farm and project level

#### Qualifying interventions

- farm-level GHG measurement system
- project-level carbon accounting
- country-specific emission factors
- activity-data collection for AFOLU
- farm or project MRV protocol
- GHG calculator validation or deployment

#### Required outcomes

- more accurate emissions estimates
- systematic spatial and temporal emissions data
- monitoring of mitigation results
- reduced reliance on default IPCC factors
- producer-supported emissions measurement

#### Mandatory qualifiers

- greenhouse-gas emissions measurement
- farm-level or project-level application

#### Disqualifiers

- national inventory improvement with no farm or project component
- generic climate data collection unrelated to emissions
- emissions target without a measurement system
- tool mentioned but not adopted, tested, or operationalized

#### Relevant actors or beneficiaries

- producer

#### Scale

- farm
- project
- producer
- AFOLU subsector

#### Commonly confused with

- 0B
- 0I

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 0B

**Improve farmers’ and other value chains actors’ use of transparent and recognized tools to monitor their emissions**

- **Scale requirement** · `mandatory`
- **Domain Other action** · `false`

#### Full description

Measuring emissions is closely tied with the increase of incentives - both positive and negative - for farmers and other land users to reduce their emissions. These incentives may take the form of carbon payments or compliance requirements. Beyond developing tools and measurement solutions adapted to different types of producers (e.g. by size or production system), there is a need for strong capacity-building efforts. These efforts should support the adoption and acceptance of such tools.

#### Required object

- farmers’ and other value chains actors’ use of transparent and recognized tools to monitor their emissions

#### Qualifying interventions

- producer training on recognized emissions tools
- value-chain emissions monitoring platform
- transparent GHG calculator for producers
- capacity building for carbon accounting
- incentive or compliance system linked to measured emissions
- adaptation of tools by producer size or production system

#### Required outcomes

- adoption and acceptance of emissions-monitoring tools
- credible producer-level emissions reporting
- access to carbon payments or compliance mechanisms
- improved emissions-management decisions

#### Mandatory qualifiers

- use by farmers or other agrifood value-chain actors
- transparent and recognized emissions-monitoring tools

#### Disqualifiers

- tool development with no user adoption or capacity-building plan
- general digital agriculture training
- carbon payment with no recognized measurement tool
- corporate reporting that excludes producers and value-chain actors

#### Relevant actors or beneficiaries

- farmer
- fisher
- forester
- processor
- value-chain actor
- producer organization

#### Scale

- farmer
- fisher
- forester
- processor
- value-chain actor
- producer organization

#### Commonly confused with

- 0A
- 0K

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 0C

**Improve international cooperation to agree on common principles for measurement of emissions at the product and value chain level**

- **Scale requirement** · `mandatory`
- **Domain Other action** · `false`

#### Full description

To minimize the conflict of interest within the private sector and limit the risk of trade policy conflicts, countries should engage in discussions to define common metrics and mutually recognized tools.

#### Required object

- international cooperation to agree on common principles for measurement of emissions at the product and value chain level

#### Qualifying interventions

- international agreement on emissions metrics
- mutual recognition of carbon-accounting tools
- harmonized product carbon-footprint methodology
- cross-country value-chain emissions standard
- international technical dialogue on common measurement principles

#### Required outcomes

- comparable product and value-chain emissions measurement
- reduced trade conflict
- reduced private-sector conflicts of interest
- mutual recognition across jurisdictions

#### Mandatory qualifiers

- international or cross-border cooperation
- common or mutually recognized emissions-measurement principles
- product or value-chain level

#### Disqualifiers

- domestic-only MRV rules
- general climate cooperation without common metrics
- product label with no international harmonization
- trade agreement unrelated to emissions measurement

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- international
- regional
- cross-border product
- global value chain

#### Commonly confused with

- 9L

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 0D

**Improve the information regarding diet consumption by household and individual**

- **Scale requirement** · `mandatory`
- **Domain Other action** · `false`

#### Full description

There is a lack of regular and reliable data on dietary consumption at the household and individual levels, especially regarding how diets change in response to new policies. This gap makes it difficult to evaluate the impact of interventions and track progress in diet quality. To address this, both traditional methods (such as surveys) and modern tools (including AI-based solutions) should be scaled up. Special attention should be given to improving data collection among vulnerable groups.

#### Required object

- the information regarding diet consumption by household and individual

#### Qualifying interventions

- household dietary-consumption survey
- individual food-consumption survey
- repeated diet-quality monitoring
- digital or AI-enabled dietary data collection
- vulnerable-group dietary surveillance
- policy-impact tracking on diets

#### Required outcomes

- regular and reliable diet-consumption data
- measurement of diet quality
- assessment of dietary response to policy
- better coverage of vulnerable groups

#### Mandatory qualifiers

- dietary consumption measured at household or individual level

#### Disqualifiers

- food availability or supply data only
- nutrition outcome data without consumption measurement
- one-off awareness campaign
- aggregate expenditure data with no dietary-consumption inference

#### Relevant actors or beneficiaries

- household
- individual
- vulnerable population

#### Scale

- household
- individual
- subnational
- national
- vulnerable population

#### Commonly confused with

- 4B
- 0G

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 0E

**Improve the information regarding the nutritional contents of food**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Food composition tables should be regularly updated and reflect subnational specificities to ensure accurate translation of dietary patterns into nutritional information. In many countries - particularly low-income ones - these tables are outdated, sometimes by several decades, making it difficult to monitor changes in nutrient intake. This gap is especially problematic given evolving consumer habits, including changes in cooking practices, shifts in food processing driven by the private sector, and increased fortification efforts. Changes in the nutritional composition of primary products - particularly due to the impact of climate change on nutrient density in crops - further heighten the need for regularly updated food composition tables.

#### Required object

- the information regarding the nutritional contents of food

#### Qualifying interventions

- update food composition tables
- subnational food nutrient database
- laboratory analysis of food nutrient content
- monitoring of fortification and processing effects
- monitoring climate impacts on crop nutrient density

#### Required outcomes

- accurate translation of diets into nutrient intake
- current and locally relevant nutrient composition data
- tracking changes in food nutrient value
- improved nutrition monitoring

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- diet survey with no food-composition component
- food safety testing only
- front-of-pack label without underlying composition data
- generic nutrition research not updating a food composition system

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- food item
- processed food
- primary product
- subnational
- national

#### Commonly confused with

- 4C
- 4J

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 0F

**Improve the collection of sex-disaggregated data in agrifood systems**

- **Scale requirement** · `mandatory`
- **Domain Other action** · `false`

#### Full description

The lack of gender- and climate-related data remains a major barrier to inclusive, informed and efficient policy design. Systematic collection and analysis of sex-disaggregated data in the agriculture and environment sectors is needed to better assess the differentiated impacts of climate actions and risks on women and girls.

#### Required object

- the collection of sex-disaggregated data in agrifood systems

#### Qualifying interventions

- systematic sex-disaggregated data collection
- gender-responsive agriculture dataset
- sex-disaggregated climate-risk assessment
- gender analysis of agrifood policies
- women-and-girls impact monitoring

#### Required outcomes

- visibility of differentiated impacts on women and girls
- gender-responsive policy design
- inclusive and efficient climate or agrifood action
- reduced gender data gaps

#### Mandatory qualifiers

- sex-disaggregated data
- agrifood or climate-relevant context

#### Disqualifiers

- women named only as beneficiaries with no sex-disaggregated data
- gender-neutral dataset
- sex-disaggregated employment data unrelated to agrifood or climate
- qualitative inclusion statement without data collection or analysis

#### Relevant actors or beneficiaries

- household
- individual

#### Scale

- agriculture sector
- environment sector
- agrifood system
- household
- individual

#### Commonly confused with

- 9M
- 9N

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 0G

**Improve SDG 2 indicators to better track access to and consumption of healthy diets**

- **Scale requirement** · `mandatory`
- **Domain Other action** · `false`

#### Full description

Currently SDG 2 has no indicator designed to track the quality of diets and its consumption. This should be addressed by 2025 and be a key part of the post-2030 Agenda strategy.

#### Required object

- sDG 2 indicators to better track access to and consumption of healthy diets

#### Qualifying interventions

- new SDG 2 diet-quality indicator
- indicator for access to healthy diets
- indicator for consumption of healthy diets
- post-2030 diet-quality monitoring framework
- national adoption of internationally comparable healthy-diet indicators

#### Required outcomes

- formal tracking of healthy-diet access and consumption
- closing the SDG 2 diet-quality indicator gap
- comparable progress monitoring

#### Mandatory qualifiers

- formal indicator for access to or consumption of healthy diets
- SDG 2 or comparable national/international monitoring framework

#### Disqualifiers

- food insecurity indicator only
- dietary guideline publication without an indicator
- nutrition target with no measurable diet-quality indicator
- project monitoring indicator not linked to broader SDG 2 tracking

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- SDG framework
- national indicator system
- international monitoring
- post-2030 agenda

#### Commonly confused with

- 0D
- 4B

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 0H

**Improve the data on land tenure, aquatic resource use, forest use, and land use**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Strengthening data systems on land tenure, aquatic resource use, forest use, and land use requires combining remote sensing with ground-truthing and community engagement. This integrated approach helps ensure recognition of access rights and enables effective monitoring of changes over time.

#### Required object

- the data on land tenure, aquatic resource use, forest use, and land use

#### Qualifying interventions

- land-tenure data system
- aquatic-resource use registry
- forest-use monitoring
- land-use monitoring
- remote sensing combined with ground-truthing
- community-validated resource-rights mapping

#### Required outcomes

- recognition of access and tenure rights
- reliable monitoring of resource-use change
- integrated spatial and community evidence
- improved land and natural-resource governance

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- remote sensing with no ground validation or rights component
- cadastral reform unrelated to natural-resource use
- resource inventory with no monitoring over time
- land-use plan with no underlying data system

#### Relevant actors or beneficiaries

- community

#### Scale

- parcel
- community
- landscape
- watershed
- forest
- aquatic resource

#### Commonly confused with

- 5H
- 6K
- 6L

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 0I

**Improve measuring and monitoring of agricultural productivity while taking into account non-monetized inputs**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Increasing productivity with full consideration of all factors of production and externalities is a necessity for achieving the goals of this roadmap. The lack of systematic approach, at the meso- and commodity level, does not allow monitoring progresses and guiding actions. Mobilizing information from farm and firm surveys, the System of National Accounts and environmental accounting, as well as methods that originated from True Cost Accounting (TCA) could contribute to this goal.

#### Required object

- measuring and monitoring of agricultural productivity while taking into account non-monetized inputs

#### Qualifying interventions

- multi-factor agricultural productivity measurement
- meso-level productivity monitoring
- commodity-level productivity accounts
- farm and firm survey integration
- environmental-economic accounting
- true-cost accounting of non-monetized inputs and externalities

#### Required outcomes

- productivity estimates reflecting all factors and externalities
- better monitoring of productivity progress
- evidence for policy guidance
- recognition of non-monetized inputs

#### Mandatory qualifiers

- agricultural productivity measurement
- non-monetized inputs, externalities, environmental accounting, or true-cost elements

#### Disqualifiers

- yield measurement only
- GDP or value-added statistics with no non-monetized inputs
- true-cost study unrelated to productivity monitoring
- productivity target without a measurement method

#### Relevant actors or beneficiaries

- firm

#### Scale

- farm
- firm
- commodity
- subsector
- meso economy
- national accounts

#### Commonly confused with

- 3I
- 3K

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 0J

**Improve early warning systems and access to them**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Develop strong Early Warning Systems, covering the various risks and disruptions (animal health, drought & weather events, market disruptions, famine) to foster resilience. They combine Earth Observation and ground level observations, including markets data. Several systems already exist and are publicly available (see FAO’s GIEWS Earth Observation, Integrated Food Security Phase Classification (IPC), Empres-i). Increase the inclusive access to these tools, especially towards most vulnerable groups. Expand women’s access to digital technologies. Consider the needs of women and to varying levels of literacy and access to digital tools and the internet.

#### Required object

- early warning systems and access to them

#### Qualifying interventions

- multi-hazard early warning system
- animal-health alert system
- drought or weather early warning
- market-disruption or famine warning
- earth observation combined with ground and market data
- inclusive dissemination of warnings
- women's digital access for warnings

#### Required outcomes

- earlier detection of shocks
- preparedness and resilience
- inclusive access to actionable warnings
- coverage of vulnerable and low-literacy groups

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- weather forecast service with no warning or response function
- emergency response plan with no early warning
- data portal inaccessible to intended users
- single-risk monitoring unrelated to agrifood resilience

#### Relevant actors or beneficiaries

- community
- producer
- women

#### Scale

- national
- regional
- community
- producer
- vulnerable group
- women

#### Commonly confused with

- 3J

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 0K

**Protect intellectual property rights and access to data generated by farmers, fishermen and foresters**

- **Scale requirement** · `mandatory`
- **Domain Other action** · `false`

#### Full description

Precision agriculture and other technological innovations increasingly rely on large volumes of data collected at the producer level. While agricultural technology providers offer valuable services by processing and analyzing these data, the absence of clear best practices on data protection and valuation raises concerns about potential misuse and unfair practices. Ensuring farmers’ data privacy and confidentiality requires improved governance frameworks that involve all relevant stakeholders. These frameworks should also address challenges related to cross-border data transfers.

#### Required object

- intellectual property rights and access to data generated by farmers, fishermen and foresters

#### Qualifying interventions

- producer-data governance framework
- farm data privacy rule
- fisher or forester data-rights protection
- data ownership and valuation rules
- confidentiality safeguards
- cross-border producer-data transfer rules
- multi-stakeholder agricultural data governance

#### Required outcomes

- protected intellectual property and privacy
- fair access to and use of producer-generated data
- prevention of misuse and unfair practices
- trusted digital agriculture ecosystem

#### Mandatory qualifiers

- data generated by farmers, fishers, or foresters
- rights, ownership, access, privacy, confidentiality, or valuation safeguards

#### Disqualifiers

- general cybersecurity policy
- open-data mandate that ignores producer rights
- intellectual property reform unrelated to producer-generated data
- digital agriculture project with no privacy, ownership, access, or valuation rules

#### Relevant actors or beneficiaries

- farmer
- fisher
- forester
- ag-tech provider

#### Scale

- farmer
- fisher
- forester
- ag-tech provider
- cross-border data system

#### Commonly confused with

- 0H
- 9A

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 0L

**Data - Other ongoing or planned activities not mentioned above which you deem relevant**

- **Scale requirement** · `contextual`
- **Domain Other action** · `true`

#### Full description

Other data-related activities.

#### Required object

- substantive data intervention not covered by a more specific Roadmap Action

#### Qualifying interventions

- substantive data-system, data-governance, measurement, monitoring, or information-access intervention not covered by actions 0A–0K

#### Required outcomes

- improved evidence, accountability, inclusiveness, or decision-making for agrifood transformation

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- activity already classifiable under actions 0A–0K
- generic research with no data-system or governance intervention
- data collection unrelated to agrifood systems

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- agrifood data domain

#### Commonly confused with

*No entries in the source.*

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `true` |
| `require_no_matching_specific_action_in_domain` | `true` |
| `specific_action_range_test_required` | `"0A–0K"` |

## Livestock

[1A](#1a) · [1B](#1b) · [1C](#1c) · [1D](#1d) · [1E](#1e) · [1F](#1f) · [1G](#1g) · [1H](#1h) · [1I](#1i) · [1J](#1j)

### 1A

**Improve livestock productivity through better genetics**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Increasing productivity and reducing GHG emissions per unit of product can be achieved through improved livestock genetics. It is important to select breeds that are well adapted to both current and future climate conditions. At the same time, protecting livestock biodiversity is essential to avoid genetically homogenous animal populations, which could contribute to the emergence and spread of diseases or lead to the overutilization of antibiotics.

#### Required object

- livestock productivity through better genetics

#### Qualifying interventions

- livestock breeding program
- genetic improvement
- climate-adapted breed selection
- conservation of animal genetic resources
- genomic or reproductive technology for livestock

#### Required outcomes

- higher livestock productivity
- lower emissions per unit of product
- climate adaptation
- maintained livestock biodiversity
- reduced disease vulnerability

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- herd expansion without genetic improvement
- importation of breeds with no climate adaptation or biodiversity safeguard
- animal health program only
- productivity target with no breeding or genetics intervention

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- herd
- flock
- breed
- farm
- national breeding system

#### Commonly confused with

*No entries in the source.*

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 1B

**Improve feeding practices in relevant locations to ensure sustainable intensification**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

To boost efficiency, producers should intensify production in extensive systems and promote livestock fattening solutions. They should also use more digestible feeds, provide seasonal feed supplementation - including, but not limited to, lipids - and adopt new feed solutions such as seaweed or insects. Crop residues could be used for feed, thereby improving their valuation and avoiding their burning. In parallel, planting pastures with improved grasses and legumes could enhance forage quality. Beyond increasing overall productivity, adapted feed can also help address specific challenges like methane emissions. For instance, seaweed or methane inhibitors added to existing feed recipes can reduce emissions from enteric fermentation.

#### Required object

- feeding practices in relevant locations to ensure sustainable intensification

#### Qualifying interventions

- improved forage and feed digestibility
- seasonal feed supplementation
- livestock fattening in extensive systems
- methane-reducing feed additive
- improved grasses and legumes
- crop-residue use as feed
- alternative feed such as seaweed or insects

#### Required outcomes

- higher feed efficiency and livestock productivity
- sustainable intensification
- lower enteric methane
- reduced residue burning
- improved forage quality

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- feed subsidy with no practice or sustainability condition
- general pasture restoration without a feeding component
- animal nutrition research with no adoption measure
- increased feed production that raises land pressure without efficiency gains

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- livestock farm
- pasture
- extensive production system
- feed industry interface

#### Commonly confused with

- 1D

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 1C

**Protect animal health through improved veterinary services and animal disease surveillance**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Investing in veterinary services and animal disease surveillance is crucial to improving animal health and welfare, reducing the economic impact of animal diseases, improving food safety, and reducing risks of antimicrobial resistance. This includes, but is not limited to, increased coverage of livestock vaccination.

#### Required object

- animal health through improved veterinary services and animal disease surveillance

#### Qualifying interventions

- veterinary service expansion
- animal disease surveillance
- livestock vaccination coverage
- animal health laboratory or reporting system
- antimicrobial stewardship in animal health
- veterinary workforce or infrastructure strengthening

#### Required outcomes

- improved animal health and welfare
- reduced disease losses
- improved food safety
- reduced antimicrobial resistance risk
- earlier disease detection

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- human health surveillance only
- feed safety measure without veterinary or disease component
- livestock insurance without animal-health services
- productivity intervention with no animal-health mechanism

#### Relevant actors or beneficiaries

- livestock population

#### Scale

- livestock population
- farm
- veterinary system
- national or cross-border surveillance

#### Commonly confused with

- 0J

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 1D

**Change the feed industry and promote new sources of proteins for feed**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

The livestock sector can shift to alternative feed sources to reduce its environmental footprint on both land and sea. This includes promoting circular economy approaches that reuse food loss and waste, as well as developing innovative protein sources such as algae, fungi, microbes, and insects. These solutions must be developed and implemented without compromising feed safety.

#### Required object

- the feed industry and promote new sources of proteins for feed

#### Qualifying interventions

- alternative protein feed production
- food-loss or waste reuse as animal feed
- algae, fungi, microbial, or insect protein for feed
- circular feed-industry model
- feed-safety standards for novel feed sources

#### Required outcomes

- reduced land and marine footprint of feed
- safe diversification of feed protein sources
- productive reuse of food loss and waste
- more sustainable feed industry

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- alternative protein for direct human consumption only
- waste-to-energy with no feed use
- conventional feed expansion
- novel feed promotion without safety controls

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- feed industry
- livestock value chain
- aquatic or land resource footprint

#### Commonly confused with

- 7I
- 8G

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 1E

**Restore degraded pasture and improve grazing management practices**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Improving grazing management can enhance soil carbon sequestration, reduce the risk of land degradation, and support long-term productivity. Degraded pasture should be restored and planted with improved grasses and legumes. Where feasible, applying nitrification inhibitors on pastureland can also help reduce N2O emissions.

#### Required object

- degraded pasture and improve grazing management practices

#### Qualifying interventions

- degraded-pasture restoration
- managed or rotational grazing
- improved pasture grasses and legumes
- pasture soil-carbon management
- nitrification inhibitor on pasture

#### Required outcomes

- restored pasture productivity
- reduced land degradation
- higher soil carbon sequestration
- lower nitrous oxide emissions
- sustainable grazing pressure

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- afforestation that removes viable grazing without integrated planning
- pasture expansion into natural ecosystems
- livestock intensification with no grazing-management measure
- soil restoration outside pasture or grazing systems

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- pasture
- rangeland
- grazing system
- livestock landscape

#### Commonly confused with

- 3H
- 6D
- 6E

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 1F

**Change the livestock population to match not only nutritional needs but also environmental opportunities and constraints**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

The livestock sector includes a wide variety of animals, each with different GHG footprints and nutritional profiles. Under current practices, shifting from large ruminants to small ruminants, and from ruminants to monogastric animals - particularly poultry - can significantly reduce the GHG impact of animal-based food products.

#### Required object

- the livestock population to match not only nutritional needs but also environmental opportunities and constraints

#### Qualifying interventions

- livestock species-composition planning
- shift from large to small ruminants
- shift from ruminants to monogastrics
- herd-structure adjustment based on nutrition and environment
- production planning by species-specific footprint

#### Required outcomes

- lower GHG footprint of animal-source foods
- livestock population aligned with nutritional needs
- livestock population aligned with environmental carrying capacity
- efficient use of ecological opportunities

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- general herd reduction with no nutrition or environmental rationale
- breed improvement within one species
- consumer diet shift only
- poultry expansion with no assessment of environmental constraints

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- national herd
- regional livestock system
- species mix
- food-system planning

#### Commonly confused with

*No entries in the source.*

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 1G

**Make changes towards integrated production regimes such as integrated silvopastoral production regimes, integrated crop-livestock systems or livestock-energy complex**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Integrated production regimes can enhance sustainability by creating synergies across sectors. For example, integrated silvopastoral systems can help reduce deforestation, accelerate reforestation or afforestation, support biodiversity, and conserve ecosystem services within production systems. Similarly, integrated crop–livestock systems can improve nutrient management, while livestock–energy complexes can convert manure and slaughterhouse waste into biogas or biofertilizer.

#### Required object

- integrated production regimes such as integrated silvopastoral production regimes, integrated crop-livestock systems or livestock-energy complex

#### Qualifying interventions

- silvopastoral system
- integrated crop-livestock system
- livestock-energy complex
- manure or slaughter-waste biogas
- integrated nutrient cycling
- tree-livestock production integration

#### Required outcomes

- cross-sector production synergies
- reduced deforestation or enhanced restoration
- better nutrient management
- biogas or biofertilizer production
- income diversification
- biodiversity and ecosystem-service benefits

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- single-sector livestock productivity measure
- standalone biogas plant not linked to livestock production
- tree planting with no livestock integration
- crop-livestock coexistence without operational integration

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- farm
- landscape
- livestock production unit
- integrated production system

#### Commonly confused with

- 3E
- 5L
- 8K
- 8O

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 1H

**Improve the adoption by livestock producers of certification and labelling schemes**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

The adoption of certification and labelling schemes by livestock producers can help promote and incentivize low-carbon practices and zero-deforestation. However, access barriers - particularly for smallholders - should be addressed, given the potential cost implications of participating in such schemes.

#### Required object

- the adoption by livestock producers of certification and labelling schemes

#### Qualifying interventions

- livestock certification scheme
- low-carbon livestock label
- zero-deforestation livestock standard
- traceability for certified livestock products
- smallholder support to meet certification requirements

#### Required outcomes

- adoption of low-carbon or zero-deforestation practices
- credible market differentiation
- reduced smallholder access barriers
- improved environmental compliance

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- generic quality or food-safety certification
- label with no environmental performance criteria
- consumer awareness campaign without producer adoption
- mandatory traceability unrelated to low-carbon or zero-deforestation objectives

#### Relevant actors or beneficiaries

- livestock producer
- smallholder
- processor

#### Scale

- livestock producer
- smallholder
- processor
- livestock product value chain

#### Commonly confused with

*No entries in the source.*

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 1I

**Change public livestock farm policies to be realigned with previous objectives**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Subsidies that encourage overgrazing, excessive use of antibiotics, or production in environmentally inefficient locations should be phased out. Instead, support should be redirected toward promoting the development and adoption of improved breeds, the use of adequate and innovative feed, and the implementation of integrated production systems that reduce environmental impact - including forest degradation and deforestation.

#### Required object

- public livestock farm policies to be realigned with previous objectives

#### Qualifying interventions

- phase-out of harmful livestock subsidies
- reform of antibiotic-linked or overgrazing incentives
- redirection of support to improved breeds
- support for adequate or innovative feed
- support for integrated livestock systems
- location-sensitive livestock policy reform

#### Required outcomes

- reduced overgrazing and antibiotic misuse
- lower deforestation and forest degradation
- adoption of sustainable livestock practices
- better alignment of farm support with climate and nutrition objectives

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- new livestock subsidy with no environmental condition
- general budget increase for livestock
- production growth target without policy realignment
- temporary project incentive not reforming public livestock policy

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- national livestock policy
- subsidy program
- farm-support portfolio
- livestock-producing region

#### Commonly confused with

*No entries in the source.*

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 1J

**Livestock - Other ongoing or planned activities not mentioned above which you deem relevant**

- **Scale requirement** · `contextual`
- **Domain Other action** · `true`

#### Full description

Other livestock-related activities.

#### Required object

- substantive livestock intervention not covered by a more specific Roadmap Action

#### Qualifying interventions

- substantive livestock intervention not covered by actions 1A–1I

#### Required outcomes

- improved livestock sustainability, productivity, resilience, nutrition contribution, or inclusion

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- activity already classifiable under actions 1A–1I
- animal-related activity outside livestock production or value chains
- generic agriculture action with no livestock-specific mechanism

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- livestock domain

#### Commonly confused with

*No entries in the source.*

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `true` |
| `require_no_matching_specific_action_in_domain` | `true` |
| `specific_action_range_test_required` | `"1A–1I"` |

## Fisheries and Aquaculture

[2A](#2a) · [2B](#2b) · [2C](#2c) · [2D](#2d) · [2E](#2e) · [2F](#2f) · [2G](#2g) · [2H](#2h) · [2I](#2i) · [2J](#2j)

### 2A

**Improve sustainability practices in fisheries to support long-term productivity of fisheries and to address growing demand for the sector**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Implement sustainable fishing practices that support biodiversity, ecosystem restoration, climate change mitigation, and resilience to stressors. Shift the energy mix use in fisheries and fishing fleet towards renewable and low-carbon fuel (e.g. ammonia).

#### Required object

- sustainability practices in fisheries to support long-term productivity of fisheries and to address growing demand for the sector

#### Qualifying interventions

- sustainable fishing practice
- ecosystem-based fisheries measure
- fish-stock restoration
- fishing-fleet decarbonization
- renewable or low-carbon marine fuel
- bycatch or habitat-impact reduction

#### Required outcomes

- long-term fisheries productivity
- biodiversity conservation and ecosystem restoration
- climate mitigation
- resilience to environmental stressors
- lower fleet emissions

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- aquaculture-only intervention
- fleet modernization with no sustainability or emissions condition
- short-term catch expansion
- marine conservation measure with no fisheries-practice component

#### Relevant actors or beneficiaries

- capture fishery
- fishery management area

#### Scale

- capture fishery
- fishing fleet
- marine or inland ecosystem
- fishery management area

#### Commonly confused with

- 2F

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 2B

**Improve productivity of aquaculture and foster guidance on Good Aquaculture Practices (GAPs)**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Develop and disseminate comprehensive guidelines to ensure sustainable and responsible aquaculture practices. Invest in and adopt fish varieties with improved genetics. Shift to low-GHG feed for aquaculture. Limit the use of antibiotics in aquaculture and rely on solar panels and other renewable sources to power aquaculture installation.

#### Required object

- productivity of aquaculture and foster guidance on Good Aquaculture Practices (GAPs)

#### Qualifying interventions

- Good Aquaculture Practices guideline
- sustainable aquaculture standard
- improved fish genetics
- low-GHG aquaculture feed
- antibiotic reduction in aquaculture
- renewable-powered aquaculture facility

#### Required outcomes

- higher aquaculture productivity
- responsible and sustainable production
- lower GHG emissions
- reduced antimicrobial risk
- improved resource efficiency

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- capture-fisheries management
- aquaculture expansion with no GAP or sustainability safeguards
- fish health action with no broader production-practice component
- renewable energy project not serving aquaculture

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- aquaculture farm
- hatchery
- pond or cage system
- aquaculture value chain

#### Commonly confused with

- 2G

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 2C

**Improve effective policies and governance of fisheries and aquaculture**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Facilitate adoption and implementation of international instruments, coordination mechanisms and guidelines supporting responsible fisheries governance. Foster national, regional and global governance frameworks that facilitate sustainable aquaculture development, integrate the sector into cross-sectoral policies, and enable financial investments.

#### Required object

- effective policies and governance of fisheries and aquaculture

#### Qualifying interventions

- implementation of international fisheries instruments
- responsible fisheries governance framework
- cross-sector aquaculture policy integration
- national or regional coordination mechanism
- regulatory framework enabling sustainable fisheries or aquaculture investment

#### Required outcomes

- effective and accountable sector governance
- policy coherence
- responsible fisheries management
- sustainable aquaculture development
- enabled financial investment

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- individual farm practice only
- general ocean governance with no fisheries or aquaculture component
- investment fund with no governance framework
- international cooperation without adoption or implementation of instruments

#### Relevant actors or beneficiaries

- fisheries and aquaculture institutions

#### Scale

- national
- regional
- global
- cross-sector governance
- fisheries and aquaculture institutions

#### Commonly confused with

- 9I
- 9M

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 2D

**Protect fishers and fish workers with social protection and inclusive access**

- **Scale requirement** · `mandatory`
- **Domain Other action** · `false`

#### Full description

Increase capacity of and access to social protection, decent working conditions, and safety at sea for fishers and fish workers. Enhance safety standards for fishing vessels. Promote women and youth employment in fisheries.

#### Required object

- fishers and fish workers with social protection and inclusive access

#### Qualifying interventions

- social protection for fishers
- decent-work standards for fish workers
- safety-at-sea program
- fishing-vessel safety standard
- women and youth employment measure in fisheries
- occupational protection for fish workers

#### Required outcomes

- reduced livelihood vulnerability
- safer working conditions
- inclusive employment
- improved access to social protection
- reduced fatalities and occupational risk

#### Mandatory qualifiers

- fishers or fish workers as beneficiaries
- social protection, decent work, occupational safety, or safety at sea

#### Disqualifiers

- resource-access policy without worker protection
- general coastal social protection with no fisher targeting
- vessel modernization only
- aquaculture productivity action without labor or social-protection measures

#### Relevant actors or beneficiaries

- fisher
- fish worker
- women
- youth
- coastal community

#### Scale

- fisher
- fish worker
- fishing vessel
- women
- youth
- coastal community

#### Commonly confused with

- 2E
- 9D
- 9E

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 2E

**Protect equitable access to resources among those engaging in fishing and aquaculture activities**

- **Scale requirement** · `mandatory`
- **Domain Other action** · `false`

#### Full description

Ensure inclusive, sustainable and equitable access to fisheries, land and water resources for those engaging in fishing and aquaculture activities.

#### Required object

- equitable access to resources among those engaging in fishing and aquaculture activities

#### Qualifying interventions

- equitable fisheries-access right
- secure access to fishing grounds
- aquaculture land or water access
- community or small-scale resource allocation
- inclusive tenure or licensing arrangement

#### Required outcomes

- inclusive and equitable resource access
- secure livelihoods
- sustainable use of fisheries, land, and water resources

#### Mandatory qualifiers

- equitable access to fisheries, land, or water resources
- people engaged in fishing or aquaculture

#### Disqualifiers

- conservation closure with no equity or access provision
- commercial licensing reform that excludes small-scale users
- social protection without resource rights
- generic land reform unrelated to fishing or aquaculture

#### Relevant actors or beneficiaries

- small-scale fisher
- aquaculture producer
- community

#### Scale

- small-scale fisher
- aquaculture producer
- community
- fishing ground
- land and water resource

#### Commonly confused with

- 2D
- 5H
- 6L

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 2F

**Improve effective fisheries management by using innovative data and information systems**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Effective Fisheries Management using innovative data and information systems could support policy formulation, regular monitoring, and reporting on the state of fisheries. Implement management plans that consider ecological, social and economic objectives. Develop data on the performance and profitability of fleets.

#### Required object

- effective fisheries management by using innovative data and information systems

#### Qualifying interventions

- innovative fisheries data system
- regular fish-stock or fleet monitoring
- fisheries management plan
- ecological-social-economic fisheries assessment
- fleet performance and profitability database
- digital reporting for fisheries

#### Required outcomes

- evidence-based fisheries policy
- regular monitoring and reporting
- effective management
- balanced ecological, social, and economic objectives
- improved fleet-performance knowledge

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- data collection with no management or reporting use
- aquaculture technology platform
- catch target with no data system
- marine research unrelated to fisheries management

#### Relevant actors or beneficiaries

- fishery

#### Scale

- fishery
- fleet
- management area
- national or regional information system

#### Commonly confused with

- 0L
- 2C

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 2G

**Improve technology adoption in aquaculture**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Encourage innovative technology adoption and investment in climate-smart aqua-business to improve operations and sustainability. Develop innovation transfer and upscale successful aquaculture examples through cooperation programs and public-private partnerships.

#### Required object

- technology adoption in aquaculture

#### Qualifying interventions

- climate-smart aquaculture technology
- digital or automated aquaculture operation
- aquaculture innovation investment
- technology-transfer program
- public-private aquaculture partnership
- scaling of successful aquaculture models

#### Required outcomes

- improved aquaculture operations and sustainability
- innovation adoption
- commercial scaling
- knowledge and technology transfer
- climate resilience

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- research prototype with no adoption or scaling pathway
- capture-fisheries technology
- finance program with no technology component
- general aquaculture expansion using conventional practices

#### Relevant actors or beneficiaries

- aquaculture enterprise

#### Scale

- aquaculture enterprise
- aqua-business
- farm
- public-private partnership
- cooperation program

#### Commonly confused with

- 2B

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 2H

**Improve access to finance for sustainable fisheries**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Both traditional and innovative finance solutions, such as blue bonds, could contribute to improve access to finance for sustainable fisheries.

#### Required object

- access to finance for sustainable fisheries

#### Qualifying interventions

- sustainable-fisheries credit line
- blue bond
- blended finance for fisheries
- risk-sharing or guarantee for sustainable fisheries
- innovative fisheries investment vehicle

#### Required outcomes

- improved access to finance
- investment in sustainable fisheries
- mobilization of private or public capital

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- finance for aquaculture only
- general blue-economy finance with no fisheries allocation
- subsidy for catch expansion without sustainability conditions
- technical assistance with no financing mechanism

#### Relevant actors or beneficiaries

- fisher
- fisheries enterprise
- fishery infrastructure

#### Scale

- fisher
- fisheries enterprise
- fishery infrastructure
- national or international capital market

#### Commonly confused with

- 9J

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 2I

**Improve policies for small-scale aquaculture**

- **Scale requirement** · `mandatory`
- **Domain Other action** · `false`

#### Full description

Develop and integrate policies supporting small scale aquaculture into global, regional and national development agendas.

#### Required object

- policies for small-scale aquaculture

#### Qualifying interventions

- small-scale aquaculture policy
- integration of small-scale aquaculture into development plans
- support framework for small aquaculture producers
- regional or national small-scale aquaculture strategy

#### Required outcomes

- recognition and development of small-scale aquaculture
- policy inclusion across development agendas
- improved livelihoods and sustainable production

#### Mandatory qualifiers

- small-scale aquaculture

#### Disqualifiers

- industrial aquaculture policy only
- small-scale capture-fisheries policy
- isolated pilot with no policy integration
- general SME policy without aquaculture provisions

#### Relevant actors or beneficiaries

- small-scale aquaculture producer
- community

#### Scale

- small-scale aquaculture producer
- community
- national
- regional
- global development agenda

#### Commonly confused with

*No entries in the source.*

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 2J

**Fisheries and Aquaculture - Other ongoing or planned activities not mentioned above which you deem relevant**

- **Scale requirement** · `contextual`
- **Domain Other action** · `true`

#### Full description

Other fisheries and aquaculture-related activities.

#### Required object

- substantive fisheries and aquaculture intervention not covered by a more specific Roadmap Action

#### Qualifying interventions

- substantive fisheries or aquaculture intervention not covered by actions 2A–2I

#### Required outcomes

- improved sustainability, productivity, governance, resilience, finance, or inclusion in fisheries and aquaculture

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- activity already classifiable under actions 2A–2I
- general ocean action with no fisheries or aquaculture mechanism
- seafood consumer action with no sector intervention

#### Relevant actors or beneficiaries

- fisheries and aquaculture domain

#### Scale

- fisheries and aquaculture domain

#### Commonly confused with

*No entries in the source.*

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `true` |
| `require_no_matching_specific_action_in_domain` | `true` |
| `specific_action_range_test_required` | `"2A–2I"` |

## Crops

[3A](#3a) · [3B](#3b) · [3C](#3c) · [3D](#3d) · [3E](#3e) · [3F](#3f) · [3G](#3g) · [3H](#3h) · [3I](#3i) · [3J](#3j) · [3K](#3k) · [3L](#3l) · [3M](#3m) · [3N](#3n)

### 3A

**Improve crop breeding and genetics**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Invest in research and development to breed crops that are high-yielding, resilient to pests and diseases, and adaptable to changing environmental conditions. This includes developing drought-resistant, heat-tolerant and pest-resistant varieties. Innovations should favor co-generation and knowledge-sharing approaches between the various stakeholders to address the needs of the farmers, processors, consumers and innovators.

#### Required object

- crop breeding and genetics

#### Qualifying interventions

- crop breeding research
- high-yield crop variety development
- drought-resistant variety
- heat-tolerant variety
- pest- or disease-resistant variety
- participatory breeding
- multi-stakeholder crop-innovation platform

#### Required outcomes

- higher and more stable yields
- resilience to climate, pests, and disease
- varieties adapted to farmer and market needs
- knowledge sharing and co-generation

#### Mandatory qualifiers

- crop breeding, genetics, varieties, seeds, or explicit target traits

#### Disqualifiers

- seed distribution with no breeding or genetic improvement
- GMO regulation alone
- crop diversification without variety development
- research with no target traits or stakeholder-use pathway

#### Relevant actors or beneficiaries

- research institution
- farmer
- processor

#### Scale

- crop
- seed system
- research institution
- farmer
- processor
- national breeding program

#### Commonly confused with

- 3I
- 3K

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 3B

**Change crop pattern and improve crop diversification**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

This is among most notable CSA practices because it allows for effective management of both economic and climate risks, and could deliver dietary benefits through increased diversity. Increasing the production of leguminous in particular could provide multiple benefits (nutrition when used for food or feed, soil health). This approach, involving multi-cropping, or intercropping, contrasts sharply with monocropping, where reliance on a single, potentially volatile or low-yield crop system amplifies the vulnerability of smallholders to food insecurity shocks. The diversification efforts include the development of traditional, and under-utilized crops that provided higher nutritional value and higher adaptation capacity to climate change. Shifting crop pattern could be also beneficial if it favors alternative to rice production.

#### Required object

- crop pattern and improve crop diversification

#### Qualifying interventions

- crop diversification
- intercropping or multi-cropping
- legume expansion
- traditional or underutilized crop development
- shift away from high-risk monocropping
- alternative to rice production
- nutrition-sensitive crop-pattern planning

#### Required outcomes

- reduced climate and economic risk
- greater dietary diversity
- improved soil health
- higher adaptation capacity
- reduced smallholder food-security vulnerability

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- crop expansion that reinforces monoculture
- variety improvement within one crop only
- market diversification with no crop-pattern change
- rice methane practice without changing crop pattern

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- farm
- cropping system
- landscape
- regional production pattern

#### Commonly confused with

- 4F

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 3C

**Improve farming practices for rice to reduce methane emissions**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

As a major source of methane emissions, and a key staple for more than 100 countries, including the most food-insecure people in these countries, rice requires a specific set of actions in order to reduce its methane emissions. It includes improving rice paddy water management, optimizing fertilizer application on paddies, expanding the adoption of dry direct seeding in rice cultivation, and promoting the partial removal of straw in rice paddies. Additional actions include application of sulphate fertilizer on rice paddies.

#### Required object

- farming practices for rice to reduce methane emissions

#### Qualifying interventions

- alternate wetting and drying
- improved rice-paddy water management
- dry direct seeding
- optimized rice fertilizer application
- partial rice-straw removal
- sulphate fertilizer on rice paddies
- rice methane mitigation package

#### Required outcomes

- reduced methane from rice cultivation
- maintained staple production and food security
- improved input efficiency

#### Mandatory qualifiers

- rice-production practices
- methane-emissions reduction

#### Disqualifiers

- general irrigation efficiency outside rice
- rice yield program with no methane measure
- rice straw use with no paddy-emissions objective
- crop diversification away from rice without rice-practice improvement

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- rice paddy
- rice farm
- irrigation scheme
- rice-producing region

#### Commonly confused with

- 6G
- 3D

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 3D

**Improve nutrient management through increased fertilizer application efficiency**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Enhancing fertilizer application efficiency is key to improving nutrient management. This can be achieved by aligning application with soil and crop needs, reducing over-application in certain areas, shifting to smarter and more innovative fertilizers, and increasing the use of organic alternatives where possible. The cultivation of leguminous crops, as food, feed or cover crops, should be promoted since they support natural nitrogen fixation. Additionally, applying nitrogen inhibitors on crop fields can help limit N2O emissions.

#### Required object

- nutrient management through increased fertilizer application efficiency

#### Qualifying interventions

- site-specific nutrient management
- fertilizer-use efficiency
- soil- and crop-needs-based application
- smart or enhanced-efficiency fertilizer
- organic fertilizer substitution
- legume nitrogen fixation
- nitrogen inhibitor on cropland

#### Required outcomes

- reduced fertilizer over-application
- improved nutrient-use efficiency
- lower nitrous oxide emissions
- maintained or improved crop productivity
- greater use of organic and biological nutrient sources

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- fertilizer subsidy that rewards volume only
- fertilizer production efficiency with no farm nutrient management
- soil testing without changes to application
- general organic agriculture action with no nutrient-management mechanism

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- crop field
- farm
- fertilizer program
- cropland

#### Commonly confused with

- 6B
- 8P

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 3E

**Improve the implementation of crop-livestock integrated production systems**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

By better integrating crop and livestock production system at the farm, or landscape level, improved synergies are activated, especially in terms of nutrient management but also in terms of income stability and diversification for producers.

#### Required object

- the implementation of crop-livestock integrated production systems

#### Qualifying interventions

- integrated crop-livestock system
- farm-level crop-livestock integration
- landscape-level crop-livestock planning
- manure-crop nutrient cycling
- integrated income diversification

#### Required outcomes

- improved nutrient management
- production synergies
- greater income stability
- diversified farm production
- resource-use efficiency

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- co-location without integration
- livestock-energy system only
- crop residue management with no livestock integration
- standalone crop or livestock productivity program

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- farm
- landscape
- crop-livestock production system

#### Commonly confused with

- 1G
- 5L

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 3F

**Protect crops through integrated pest management (IPM) to reduce the use of chemical products**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Adopt IPM strategies that use a combination of biological control, crop rotation, resistant varieties, and minimal pesticide use to manage pests sustainably, and limit the reliance on GHG-intensive pesticides. IPM also contributes to reduction of the justification to rely on the burning of crop residues.

#### Required object

- crops through integrated pest management (IPM) to reduce the use of chemical products

#### Qualifying interventions

- integrated pest management
- biological pest control
- crop rotation for pest management
- pest-resistant variety adoption
- minimal and targeted pesticide use
- alternatives to residue burning for pest control

#### Required outcomes

- reduced chemical pesticide use
- sustainable pest control
- lower GHG-intensive input dependence
- reduced crop-residue burning
- protected crop yields

#### Mandatory qualifiers

- integrated pest management or an explicit IPM package
- reduction in chemical-pesticide reliance

#### Disqualifiers

- blanket pesticide subsidy
- pest surveillance with no management response
- organic certification without IPM practices
- resistant seed deployment with no integrated strategy

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- crop field
- farm
- pest-management program
- extension system

#### Commonly confused with

- 6B

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 3G

**Improve the management of crop residues through a circular economy approach**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

The burning of crop residues remains a source of emissions and a waste of biomass. Crop residues should be used for feeding animals, reintegrated into soils or, when no other relevant alternative exists, used to produce bioenergy.

#### Required object

- the management of crop residues through a circular economy approach

#### Qualifying interventions

- ban or reduction of crop-residue burning
- crop residues as animal feed
- crop-residue incorporation into soil
- crop-residue composting
- crop-residue bioenergy as last-resort use
- residue collection and circular-use system

#### Required outcomes

- reduced open burning and emissions
- productive biomass reuse
- improved soil organic matter
- feed or energy co-benefits
- circular economy

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- waste management unrelated to crop residues
- bioenergy crop production
- residue removal that depletes soil without safeguards
- burning restriction with no feasible reuse or management pathway

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- farm
- cropland
- crop value chain
- residue aggregation system

#### Commonly confused with

- 7I
- 8G

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 3H

**Improve practices that preserve soil health and enhance carbon in soil through regenerative agriculture and climate smart practices**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Regenerative agriculture and climate-smart practices play a key role in preserving soil health and enhancing soil carbon. These practices include low or no tillage, planting cover crops, the use of compost, and exploring emerging solutions such as biochar. Increasing soil carbon not only contributes to higher and more stable yields but can also generate a new income stream for farmers through “carbon farming”.

#### Required object

- practices that preserve soil health and enhance carbon in soil through regenerative agriculture and climate smart practices

#### Qualifying interventions

- low- or no-till farming
- cover cropping
- compost application
- biochar use
- regenerative agriculture
- soil-carbon farming
- climate-smart soil practice

#### Required outcomes

- preserved soil health
- higher soil carbon
- more stable yields
- climate resilience
- farmer income from ecosystem or carbon services

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- general soil mapping
- single conservation practice with no soil-health or carbon objective
- carbon credit program with no farm-practice requirement
- organic input subsidy without regenerative management

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- cropland
- farm
- soil management system
- carbon-farming program

#### Commonly confused with

- 1E
- 6D
- 6E

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 3I

**Improve the technology adoption of digital agriculture**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Embrace innovative technologies like precision agriculture, remote sensing and digital farming tools to optimize resource use, monitor crop health, and improve decision-making in farming practices.

#### Required object

- the technology adoption of digital agriculture

#### Qualifying interventions

- precision agriculture
- remote sensing for crop management
- digital farm-management tool
- sensor or decision-support technology
- variable-rate input application
- digital monitoring of crop health

#### Required outcomes

- optimized resource use
- improved crop-health monitoring
- better farm decisions
- higher efficiency and productivity
- reduced input waste

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- general rural connectivity
- digital market platform only
- technology research with no farm adoption
- remote sensing used only for national statistics

#### Relevant actors or beneficiaries

- producer

#### Scale

- farm
- crop field
- producer
- digital agriculture service

#### Commonly confused with

- 0I
- 6H

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 3J

**Improve weather forecasting services and early warning systems to foster climate-resilient agriculture**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Improved and free weather information helps farmers make better decisions on irrigation, seeding, and treatment. It also reduces resource waste and allows them to prepare for extreme events by securing their crops and infrastructure.

#### Required object

- weather forecasting services and early warning systems to foster climate-resilient agriculture

#### Qualifying interventions

- farmer-facing weather forecast
- agricultural early warning system
- free agro-meteorological information
- seasonal advisory for irrigation or seeding
- extreme-event crop preparedness alert

#### Required outcomes

- better timing of farm decisions
- reduced resource waste
- protected crops and infrastructure
- climate-resilient agriculture
- inclusive access to weather information

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- general meteorological modernization with no farmer-facing service
- disaster relief after events only
- early warning for non-agricultural sectors
- weather data paywall that prevents intended farmer access

#### Relevant actors or beneficiaries

- farmer

#### Scale

- farmer
- crop farm
- agricultural region
- extension or digital advisory service

#### Commonly confused with

- 0J

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 3K

**Improve extension services and dissemination of information, in particular for climate-smart agriculture practices**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

To favor the adoption of improved practices, farmers need access to training, information, and extension services to strengthen their knowledge and skills in modern crop cultivation techniques and sustainable farming practices. Information should be well communicated - in accessible language - and provide precise details on key aspects of implementation, including labor requirements and the local cost of inputs.

#### Required object

- extension services and dissemination of information, in particular for climate-smart agriculture practices

#### Qualifying interventions

- agricultural extension service
- farmer field school
- training on climate-smart agriculture
- accessible-language technical guidance
- implementation-cost and labor information
- dissemination of sustainable crop practices

#### Required outcomes

- adoption of improved crop practices
- stronger farmer knowledge and skills
- informed implementation decisions
- sustained use of climate-smart agriculture

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- information campaign with no technical guidance
- research publication with no dissemination mechanism
- input distribution without training
- extension unrelated to crop cultivation or sustainable farming

#### Relevant actors or beneficiaries

- farmer
- producer organization

#### Scale

- farmer
- extension agent
- producer organization
- local agricultural service

#### Commonly confused with

- 9B
- 9M

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 3L

**Improve market access and value addition for farmers, especially women**

- **Scale requirement** · `mandatory`
- **Domain Other action** · `false`

#### Full description

Better connections to markets - including private agricultural input providers - are critical for encouraging the adoption of more diverse, resilient, and profitable cropping systems. Ensuring that farmers receive fair prices for their crops enables them to invest in long-term productivity gains, provides stronger incentives for their efforts, and improves their livelihoods.

#### Required object

- market access and value addition for farmers, especially women

#### Qualifying interventions

- farm-to-market linkage
- local or regional market infrastructure
- connection to input providers
- value-addition support
- fair-pricing mechanism
- women-focused market access
- producer aggregation or marketing organization

#### Required outcomes

- fairer farm-gate prices
- higher farmer profitability and livelihoods
- adoption of diverse and resilient crops
- investment in long-term productivity
- improved women farmers' market participation

#### Mandatory qualifiers

- farmer market access or value addition
- farmer beneficiaries; women where specified

#### Disqualifiers

- consumer market development with no farmer benefit
- export promotion with no smallholder or fair-price mechanism
- input subsidy without market linkage
- value addition for non-crop products

#### Relevant actors or beneficiaries

- farmer
- women farmer
- producer organization

#### Scale

- farmer
- women farmer
- producer organization
- crop value chain
- local or regional market

#### Commonly confused with

- 4F
- 4G
- 9J

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 3M

**Change farm policies to promote sustainable productivity enhancement and risk management instruments and shift policy incentives from support for adopting improved practices to support for sustained adoption over several years**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

To encourage reform of domestic farm policies to realign with food security and nutrition as well as climate goals, policy instruments have to evolve. Targeted support to increase the production of specific crops or the use of chemical inputs should be phased out and replaced with less distortive interventions. In particular, support for high-GHG crops should be replaced with non-discriminatory payments and incentives towards enhanced practices (e.g. through cross compliance). Importantly, the shift in policies should promote a medium- or long-term horizon for farmers to i) recover the initial costs; ii) build the nature capital associated with these practices; iii) develop know-how; and/or iv) benefit from ecosystem services payments on a regular basis. Indeed, many CSA practices could be associated with lower profits during the first years of adoption, and policies must change to address that likelihood.

#### Required object

- farm policies to promote sustainable productivity enhancement and risk management instruments and shift policy incentives from support for adopting improved practices to support for sustained adoption over several years

#### Qualifying interventions

- phase-out of crop- or chemical-input-linked support
- non-distortive farm payment
- cross-compliance for sustainable practices
- multi-year adoption incentive
- risk-management instrument
- ecosystem-service payment
- long-term support for climate-smart practices

#### Required outcomes

- sustained adoption beyond initial uptake
- alignment with food-security, nutrition, and climate goals
- recovery of transition costs
- development of natural capital and know-how
- reduced support for high-GHG crops or inputs

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- one-off adoption grant
- production subsidy for a named crop with no sustainability condition
- short-term pilot not reforming farm policy
- risk insurance with no link to sustainable productivity or transition

#### Relevant actors or beneficiaries

- multi-year producer-support program

#### Scale

- farm-policy portfolio
- subsidy scheme
- crop sector
- multi-year producer-support program

#### Commonly confused with

- 9I
- 9J

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 3N

**Crops - Other ongoing or planned activities not mentioned above which you deem relevant**

- **Scale requirement** · `contextual`
- **Domain Other action** · `true`

#### Full description

Other crop-related activities.

#### Required object

- substantive crops intervention not covered by a more specific Roadmap Action

#### Qualifying interventions

- substantive crop intervention not covered by actions 3A–3M

#### Required outcomes

- improved crop productivity, sustainability, resilience, nutrition contribution, inclusion, or policy coherence

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- activity already classifiable under actions 3A–3M
- general agriculture activity with no crop-specific mechanism
- post-harvest action better classified under Food Loss and Waste

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- crops domain

#### Commonly confused with

*No entries in the source.*

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `true` |
| `require_no_matching_specific_action_in_domain` | `true` |
| `specific_action_range_test_required` | `"3A–3M"` |

## Enabling Healthy Diets for All

[4A](#4a) · [4B](#4b) · [4C](#4c) · [4D](#4d) · [4E](#4e) · [4F](#4f) · [4G](#4g) · [4H](#4h) · [4I](#4i) · [4J](#4j) · [4K](#4k)

### 4A

**Improve Food-Based Dietary Guidelines (FBDG) including environmental considerations and their disseminations**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

FBGD are key tools for translating the principles of healthy diets - adequacy, balance, diversity, and moderation - into locally relevant recommendations. They should respect local food culture and traditions, and consider local food availability and access.
Using a systems perspective, FBDG can be developed or updated based on the latest evidence. This includes not only public health and nutrition priorities, but also sociocultural and economic factors, as well as environmental impacts from food production and processing - such as GHG emissions. By doing so, FBDG can guide policies and actions that proactively identify and balance trade-offs in the agrifood system transformation.
FBDG should be regularly updated to embed new evidence, reflect changes in dietary patterns and developments in the food industry - such as the emergence of new or alternative food sources that may replace traditional animal products.

#### Required object

- food-Based Dietary Guidelines (FBDG) including environmental considerations and their disseminations

#### Qualifying interventions

- develop or update Food-Based Dietary Guidelines
- integrate environmental impacts into dietary guidelines
- localize dietary guidance to food culture and availability
- regular evidence-based FBDG revision
- dissemination and policy use of FBDG
- integration of emerging or alternative foods into FBDG

#### Required outcomes

- locally relevant healthy-diet recommendations
- balance of nutrition, culture, affordability, and environmental impacts
- policy coherence across agrifood systems
- updated guidance reflecting dietary and industry change

#### Mandatory qualifiers

- food-based dietary guidelines
- at least one of environmental considerations, local-context adaptation, or dissemination and implementation

#### Disqualifiers

- generic nutrition strategy with no FBDG
- environmental food advice without healthy-diet criteria
- one-off dissemination of outdated guidelines
- diet recommendation that ignores local availability or culture

#### Relevant actors or beneficiaries

- population group

#### Scale

- national
- subnational
- population group
- public-health and agrifood policy

#### Commonly confused with

- 4B
- 4G

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 4B

**Improve general information on diets and nutritional outcomes**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Public campaigns are often designed with the assumption that providing generic information will lead to long-lasting behavior change. Evidence from LMICs on the impacts of public information campaigns is limited, though studies suggest that improving the overall food environment - including the affordability of foods - can be more impactful. Several systematic reviews have examined the effects of social and behavior change (SBC) activities and mass media interventions on infant and young child feeding practices, child growth, and nutritional status, and have found positive outcomes.

#### Required object

- general information on diets and nutritional outcomes

#### Qualifying interventions

- social and behavior change communication on diets
- mass-media nutrition campaign
- infant and young child feeding communication
- dietary education linked to food-environment improvements
- public information on healthy diets and nutrition outcomes

#### Required outcomes

- improved feeding practices
- healthier food choices
- better child growth or nutritional status
- sustained behavior change
- greater nutrition knowledge supported by enabling conditions

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- generic information campaign with no diet or nutrition content
- campaign outputs only with no behavior or nutrition objective
- food labelling at point of purchase
- school meal reform without a communication component

#### Relevant actors or beneficiaries

- consumer
- household
- community

#### Scale

- consumer
- caregiver
- household
- child
- community
- mass public

#### Commonly confused with

- 0D
- 0G

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 4C

**Improve food labelling to provide consumers with information, at points of purchase, about nutrient composition and the environmental and social features associated with the production of a food item**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Currently a variety of labels are available on the market, either addressing a single issue (e.g. carbon footprint, nutrient composition, worker conditions) or multiple issues (e.g. animal welfare and local production). They may help consumers recognize the composition, origin, carbon footprint and production methods of specific foods. However, the  diversity of sustainability labels on the market tends to leads to low visibility and low understanding by consumers in real-life settings. To improve their relevance for consumers and limit the risk of unnecessary trade barriers, efforts to harmonize or simplify nutrition and environmental labelling should be coordinated by public authorities at national, regional, and international levels.

#### Required object

- food labelling to provide consumers with information, at points of purchase, about nutrient composition and the environmental and social features associated with the production of a food item

#### Qualifying interventions

- nutrition labelling
- environmental or social food labelling
- front-of-pack information
- harmonization of food sustainability labels
- publicly coordinated labelling standard
- point-of-purchase disclosure of nutrient composition, origin, footprint, or production method

#### Required outcomes

- better-informed food choices
- greater consumer understanding
- simplified and credible labels
- reduced market fragmentation and trade barriers
- visibility of nutrition and sustainability attributes

#### Mandatory qualifiers

- consumer-facing food label at point of purchase
- nutrient composition and/or environmental or social production attributes

#### Disqualifiers

- producer certification with no consumer-facing label
- general food traceability with no nutrition, environmental, or social information
- advertising regulation
- voluntary label proliferation without harmonization or credibility provisions

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- food product
- retail point
- national
- regional
- international market

#### Commonly confused with

- 0E
- 9L

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 4D

**Improve nudges and architecture interventions for food selection**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Nudges and architecture interventions rely on automatic and intuitive decision-making processes in habitual settings, usually at the time and place of food selection. They can help make healthier and more sustainable food choices more effortless, more appealing, timely and regular.

#### Required object

- nudges and architecture interventions for food selection

#### Qualifying interventions

- choice architecture for food selection
- placement or default intervention
- portion or presentation nudge
- healthy or sustainable default option
- timely prompt at food-selection point
- cafeteria, retail, or online food-choice redesign

#### Required outcomes

- healthier and more sustainable food choices
- reduced effort required for good choices
- more frequent and regular selection of preferred foods
- behavior change in habitual settings

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- general nutrition information campaign
- tax or subsidy
- mandatory product reformulation
- nudge unrelated to actual food-selection context

#### Relevant actors or beneficiaries

- school

#### Scale

- retail
- canteen
- restaurant
- school
- workplace
- online food platform

#### Commonly confused with

*No entries in the source.*

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 4E

**Protect consumers and particularly children, from invasive marketing campaigns promoting unhealthy foods and beverages (ultra-processed foods, those high in sugar/salt, and addictive substances)**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Food advertising has a strong influence on consumer choices and preferences, often outweighing the impact of public campaigns promoting nutrition and healthy diets. In this context, it is essential to regulate and restrict marketing targeted at children for products with low nutritional value and potential health risks when consumed in excess.

#### Required object

- consumers and particularly children, from invasive marketing campaigns promoting unhealthy foods and beverages (ultra-processed foods, those high in sugar/salt, and addictive substances)

#### Qualifying interventions

- restriction on marketing unhealthy food and beverages
- child-directed advertising ban
- limits on promotion of ultra-processed foods
- controls on high-sugar or high-salt product marketing
- digital marketing safeguards for children
- enforcement and monitoring of food-marketing rules

#### Required outcomes

- reduced exposure of children to unhealthy-food marketing
- consumer protection
- healthier preferences and consumption
- reduced diet-related health risk

#### Mandatory qualifiers

- consumer protection from marketing of unhealthy foods or beverages
- children where the policy targets children

#### Disqualifiers

- general advertising code with no unhealthy-food provisions
- nutrition education without marketing restrictions
- product labelling only
- restriction targeting adults only without a consumer-protection rationale relevant to this action

#### Relevant actors or beneficiaries

- school environment

#### Scale

- child
- adolescent
- media
- school environment
- digital platform
- food and beverage market

#### Commonly confused with

*No entries in the source.*

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 4F

**Improve the availability of nutritious foods and enhance access to local markets to increase options and opportunities for consumers to choose diverse and nutritious foods all year long**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Providing the right food environment is essential for promoting healthy choices and empowering all consumers. Access to nutritious foods is limited in many urban locations, even where unhealthy foods may be readily available. Such contexts do not enable consumers to have the right opportunities to choose healthy diets that align with their food traditions and preferences. Developing local markets, with a steady supply of fresh produce and other diverse nutritious foods from all food groups, will address existing limitations.

#### Required object

- the availability of nutritious foods and enhance access to local markets to increase options and opportunities for consumers to choose diverse and nutritious foods all year long

#### Qualifying interventions

- local market development for nutritious foods
- steady supply of fresh produce
- market infrastructure for diverse food groups
- urban healthy-food access intervention
- seasonal supply or distribution system for nutritious foods
- support for culturally appropriate healthy-food availability

#### Required outcomes

- year-round availability of nutritious foods
- greater consumer choice and access
- more diverse diets
- healthier local food environments
- alignment with food traditions and preferences

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- farmer market access only with no nutritious-food availability condition
- general food supply expansion dominated by unhealthy products
- price subsidy with no availability measure
- nutrition campaign with no food-environment intervention

#### Relevant actors or beneficiaries

- community
- consumer food environment

#### Scale

- local market
- urban or peri-urban area
- community
- consumer food environment
- retail or distribution network

#### Commonly confused with

- 3L

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 4G

**Improve or change school food and nutrition programs and other public procurement processes associated with food distribution to ensure that meals are consistent with updated FBDG and lead to healthy diets**

- **Scale requirement** · `mandatory`
- **Domain Other action** · `false`

#### Full description

The content of the meals should be responsive to the dietary needs of children/ recipients and offer a variety of nutritious food that appeals to children and has been produced sustainably. Providing healthier meals combined with school-based food-related activities and education for children could lead to a long-lasting shift in consumer behavior and a higher valuation of nutritious and sustainably produced foods.

#### Required object

- school food and nutrition programs and other public procurement processes associated with food distribution to ensure that meals are consistent with updated FBDG and lead to healthy diets

#### Qualifying interventions

- school feeding programme
- public food procurement
- institutional meal standard
- food distribution programme
- nutrition-sensitive public procurement
- school food education linked to meals
- sustainable sourcing for public meals

#### Required outcomes

- healthy diets
- nutritionally appropriate meals
- food-based dietary guideline consistency
- dietary diversity
- sustainable food provision
- long-term healthy eating behavior

#### Mandatory qualifiers

- school food, institutional meals, or public food-distribution programme or procurement
- explicit nutritious, diverse, nutritionally adequate, dietary-needs-responsive, or FBDG-consistent meal-quality condition
- healthy-diet or nutritional-quality outcome

#### Disqualifiers

- procurement quota with no diet-quality condition
- farmer market access only
- school food distribution with calories only and no nutrition standard
- public procurement unrelated to meals or food distribution

#### Relevant actors or beneficiaries

- school
- institutional

#### Scale

- school
- institutional
- public distribution
- child
- public canteen

#### Commonly confused with

- 3L
- 7C
- 9H

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 4H

**Change food taxes and subsidies to provide consumers with an economic and rational decision-making justification for change**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Over the past decade, food and beverage taxes - such as those on sugar-sweetened beverages (SSBs) - have been primarily introduced as public health measures to combat obesity and prevent non-communicable diseases. However, their potential to contribute to climate action and broader health benefits is increasingly recognized. Despite these advantages, implementing such fiscal policies often faces significant challenges. Policymakers must navigate complex governance contexts, potential industry opposition, negative consumer perception, and address public concerns about fairness and effectiveness. One of the most pressing issues is the potential regressive impact of these taxes on low-income households, particularly those with young children. For these families, even modest increases in food prices can reduce real income and limit food consumption. On the other hand, food subsidies promoting healthy can help increasing the affordability of healthy diets, especially when targeted at low-income households.

#### Required object

- food taxes and subsidies to provide consumers with an economic and rational decision-making justification for change

#### Qualifying interventions

- tax on unhealthy food or beverage
- sugar-sweetened beverage tax
- subsidy for healthy foods
- targeted healthy-diet voucher
- fiscal measure accounting for climate and health externalities
- compensation or design feature addressing regressivity

#### Required outcomes

- economic incentive for healthier consumption
- greater affordability of healthy diets
- reduced overconsumption of unhealthy products
- public-health and climate co-benefits
- protection of low-income households from regressive effects

#### Mandatory qualifiers

- consumer-facing food taxes or subsidies
- economic incentive for healthier consumption

#### Disqualifiers

- producer subsidy only
- general VAT reform with no diet objective
- food tax solely for revenue raising
- price control that makes unhealthy food cheaper
- tax proposal with no implementation or design mechanism

#### Relevant actors or beneficiaries

- consumer
- household
- low-income household

#### Scale

- consumer
- household
- low-income household
- retail food market
- national fiscal system

#### Commonly confused with

- 4I
- 7G

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 4I

**Change food taxes and subsidies for food producers (primary producers and processors) to reduce the incentives to produce or utilize products thar are over-consumed, and to promote under-consumed products**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

As part of the farm policy repurposing agenda, realigning public incentives with the desired production pattern to ensure policy coherence is needed. Depending on the national context, and considering FBDG integrating both nutrition and GHG emissions considerations, such overconsumed products could include sugar, rice, trans fat or some animal products.

#### Required object

- food taxes and subsidies for food producers (primary producers and processors) to reduce the incentives to produce or utilize products thar are over-consumed, and to promote under-consumed products

#### Qualifying interventions

- producer tax or subsidy reform
- reduction of incentives for over-consumed products
- support for under-consumed nutritious products
- processor incentive reform
- farm-policy repurposing guided by FBDG
- production incentive incorporating GHG and nutrition criteria

#### Required outcomes

- production pattern aligned with healthy diets
- reduced supply incentives for over-consumed foods
- greater supply of under-consumed nutritious foods
- policy coherence between agriculture, nutrition, and climate

#### Mandatory qualifiers

- producer- or processor-facing food taxes or subsidies
- reduced incentives for over-consumed products or increased incentives for under-consumed products

#### Disqualifiers

- consumer tax or subsidy only
- general agricultural subsidy reform with no production-pattern or diet criterion
- support for one commodity based only on export earnings
- nutrition labelling without producer incentives

#### Relevant actors or beneficiaries

- primary producer
- food processor

#### Scale

- primary producer
- food processor
- commodity support program
- national farm and food policy

#### Commonly confused with

- 4H
- 9I

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 4J

**Change food and beverage production and processing technologies to reduce ultra-processing, improve nutrient value and enhance dietary diversity**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Prioritizing minimal processing methods can help reduce ultraprocessed products. Nutrient value can also be enhanced through fortification and biofortification. Minimal processing and reformulation can increase the advantages of healthy foods (life-shelf, cost, etc.) in comparison to ultra-processed options. Moving towards better ways of consuming existing products, such as choosing whole grain versions of pasta and bread instead of highly processed ones, can also contribute to healthier diets. Importantly, these changes could also require an adjustment of existing regulations, including in labelling, to avoid undesired effects. An example of unintended consequence could be organic plant-based meat alternative products that cannot be fortified and will have nutritional deficiencies but may be unknowingly purchased by consumers who do not perceive the disadvantages.

#### Required object

- food and beverage production and processing technologies to reduce ultra-processing, improve nutrient value and enhance dietary diversity

#### Qualifying interventions

- minimal-processing technology
- food reformulation
- fortification
- biofortification
- reduction of ultra-processing
- whole-grain or nutrient-preserving processing
- regulatory adjustment enabling safe nutrient enhancement

#### Required outcomes

- higher nutrient value
- greater dietary diversity
- healthier processed foods
- reduced ultra-processed food consumption or production
- adequate nutrient content of alternative foods

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- food safety technology only
- processing expansion that increases ultra-processing
- fortification prohibition without nutritional alternative
- labelling change with no production or processing technology change

#### Relevant actors or beneficiaries

- processor
- consumer product

#### Scale

- food manufacturer
- processor
- product formulation
- food regulation
- consumer product

#### Commonly confused with

- 0E
- 7I

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 4K

**Enabling Healthy Diets for All - Other ongoing or planned activities not mentioned above which you deem relevant**

- **Scale requirement** · `contextual`
- **Domain Other action** · `true`

#### Full description

Other enabling healthy diets for all-related activities.

#### Required object

- substantive enabling healthy diets for all intervention not covered by a more specific Roadmap Action

#### Qualifying interventions

- substantive healthy-diet or food-environment intervention not covered by actions 4A–4J

#### Required outcomes

- improved diet quality, access, affordability, information, consumer protection, or nutrition-sensitive food environments

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- activity already classifiable under actions 4A–4J
- food-security action focused only on calories or volume
- agricultural production measure with no diet-quality pathway

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- healthy-diets domain

#### Commonly confused with

*No entries in the source.*

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `true` |
| `require_no_matching_specific_action_in_domain` | `true` |
| `specific_action_range_test_required` | `"4A–4J"` |

## Forests and Wetlands

[5A](#5a) · [5B](#5b) · [5C](#5c) · [5D](#5d) · [5E](#5e) · [5F](#5f) · [5G](#5g) · [5H](#5h) · [5I](#5i) · [5J](#5j) · [5K](#5k) · [5L](#5l) · [5M](#5m) · [5N](#5n)

### 5A

**Protect existing forests and wetlands**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Halt deforestation and conversion of wetlands into agricultural land, as indicated in the COP 26 Glasgow Leader’s Declaration on forest and land-use. Zero net-deforestation is an immediate global goal but stopping gross deforestation, and the draining of wetlands, is needed to achieve mitigation objectives but also protect biodiversity. Achieving the desired level of protection could be obtained through two broad categories of measures: command-and-control solutions that comprise of rules and legislations for stopping encroachment into forests and wetlands; and market-based solutions that create (monetary) incentives for protecting forests and wetlands. By far the most well-known example is the voluntary carbon market launched under the Reducing Emissions from Deforestation and Forest Degradation (REDD+) program.

#### Required object

- existing forests and wetlands

#### Qualifying interventions

- deforestation prohibition or moratorium
- wetland conversion or drainage ban
- forest and wetland protected area
- anti-encroachment enforcement
- REDD+ or results-based conservation incentive
- payment or market incentive for ecosystem protection
- zero gross deforestation measure

#### Required outcomes

- halted deforestation and wetland loss
- protected carbon stocks and biodiversity
- avoided GHG emissions
- maintained ecosystem services

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- tree-planting programme that permits continued natural-forest loss
- zero net-deforestation accounting based only on offsets
- general conservation statement with no protection instrument
- forest production expansion without conversion safeguards

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- forest
- peatland
- wetland
- agricultural frontier
- national or landscape level

#### Commonly confused with

- 5C
- 5J

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 5B

**Identify priority landscapes for restoration**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Priority landscapes for restoration should be identified based on their high climate change mitigation and adaptation potential (emphasizing biomes like mangroves and peatlands), while also considering food security, freshwater supply and livelihoods. Afforestation programs should not lead to implantation of forest, or tree-species, in inadequate locations. The objective is not to grow any kind of trees at all costs to capture carbon. Importantly, incentivized afforestation efforts should not lead to destruction of natural ecosystems, and existing species should be protected.

#### Required object

- priority landscapes for restoration

#### Qualifying interventions

- spatial prioritization for restoration
- restoration opportunity assessment
- mapping of high-mitigation or adaptation landscapes
- mangrove or peatland restoration prioritization
- multi-criteria restoration planning
- ecological suitability screening for tree planting

#### Required outcomes

- restoration targeted to highest climate and social value
- protected food security, freshwater, and livelihoods
- avoidance of inappropriate afforestation
- protection of native ecosystems and species

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- indiscriminate tree-planting target
- restoration site selection based only on hectares or carbon
- afforestation of natural grasslands or other unsuitable ecosystems
- implementation project with no prioritization process

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- landscape
- biome
- mangrove
- peatland
- degraded land
- national restoration plan

#### Commonly confused with

- 5C

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 5C

**Implement forest and landscape restoration (FLR) strategies through integrated restoration approaches**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Forest and Landscape Restoration (FLR) strategies can not only reverse degradation and deforestation but also conserve biodiversity, support sustainable livelihoods, and mitigate climate change impacts. The FLR strategies should be integrated into national climate commitments and SDGs. Finally, restoration programs should be tailored to the landscape, and developed according to the best practices laid out with the UN Decade on Ecosystem Restoration.

#### Required object

- implement forest and landscape restoration (FLR) strategies through integrated restoration approaches

#### Qualifying interventions

- forest and landscape restoration strategy
- integrated ecosystem restoration
- restoration embedded in NDC or SDG implementation
- landscape-tailored restoration plan
- restoration based on UN ecosystem-restoration practices
- degradation-reversal programme

#### Required outcomes

- reversed degradation and deforestation
- biodiversity conservation
- sustainable livelihoods
- climate mitigation and adaptation
- coherent national restoration delivery

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- single-species plantation with no integrated restoration objective
- tree planting with no landscape or livelihood safeguards
- restoration target not linked to implementation
- urban greening unrelated to degraded forest landscapes

#### Relevant actors or beneficiaries

- local community

#### Scale

- landscape
- forest
- wetland
- national climate commitment
- local community

#### Commonly confused with

- 5A
- 5B
- 5L

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 5D

**Develop robust monitoring and measurement systems for ecosystem services of forests and wetlands**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Robust and comprehensive monitoring systems are essential to measure, report, and verify the impacts of deforestation, and forest, peatland, and wetland degradation and restoration on GHG emissions, carbon stocks (particularly for peatland and wetland degradation), carbon sequestration (especially for restoration activities), and biodiversity.

#### Required object

- robust monitoring and measurement systems for ecosystem services of forests and wetlands

#### Qualifying interventions

- forest and wetland MRV system
- deforestation and degradation monitoring
- peatland carbon-stock measurement
- restoration carbon-sequestration monitoring
- biodiversity monitoring
- remote sensing and field verification for ecosystems

#### Required outcomes

- credible measurement, reporting, and verification
- quantified GHG impacts
- tracked carbon stocks and sequestration
- tracked biodiversity and restoration performance

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- forest inventory used only for timber volume
- monitoring with no carbon, degradation, restoration, or biodiversity indicator
- project evaluation without a durable monitoring system
- national GHG inventory with no forest or wetland detail

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- forest
- peatland
- wetland
- restoration project
- landscape
- national inventory

#### Commonly confused with

- 0H

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 5E

**Mobilize financial support and investment for forest and wetland protection and restoration**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Securing financial resources and investments from both national and international sources, public and private, is essential to support protection and restoration efforts. A diverse mix of funding mechanisms should be pursued, including upfront finance options, private sector investments, green deals, equity funds, innovative instruments such as green bonds, and financial incentives linked to climate initiatives (e.g. voluntary carbon markets). Engagement with donors and mechanisms like the Green Climate Fund (GCF) and the Adaptation Fund (AF) should be encouraged to scale up impact.

#### Required object

- financial support and investment for forest and wetland protection and restoration

#### Qualifying interventions

- public finance for forest or wetland protection
- private restoration investment
- upfront conservation finance
- green bond or equity fund
- carbon-market incentive
- GCF or Adaptation Fund mobilization
- blended or donor finance for restoration

#### Required outcomes

- scaled protection and restoration
- mobilized national and international capital
- sustained financing
- greater private-sector participation

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- finance for commercial logging without sustainability conditions
- general climate finance with no forest or wetland allocation
- technical plan with no financing mechanism
- carbon market without protection or restoration outcomes

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- project
- landscape
- national programme
- public budget
- private investment
- international climate fund

#### Commonly confused with

- 9J

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 5F

**Improve stakeholder engagement in an inclusive manner, especially ensuring full and effective participation of women and Indigenous People**

- **Scale requirement** · `mandatory`
- **Domain Other action** · `false`

#### Full description

Ensure active and continuous engagement and participation of all stakeholders, in particular, Indigenous Peoples. Recognize Indigenous Peoples as key stewards and incorporate their knowledge, rights, and participation in restoration initiatives and in the sustainable management and conservation of forests. Prioritize projects led by Indigenous Peoples and address challenges related to land tenure security.

#### Required object

- stakeholder engagement in an inclusive manner, especially ensuring full and effective participation of women and Indigenous People

#### Qualifying interventions

- participatory forest or wetland governance
- Indigenous Peoples' engagement
- women's participation in restoration
- integration of Indigenous knowledge
- support for Indigenous-led conservation
- continuous stakeholder consultation
- land-tenure issue resolution for participation

#### Required outcomes

- full and effective participation
- recognized stewardship and knowledge
- inclusive and legitimate restoration
- stronger conservation outcomes
- secure participation rights

#### Mandatory qualifiers

- inclusive stakeholder participation
- women and Indigenous Peoples where relevant

#### Disqualifiers

- one-time consultation after decisions are made
- generic stakeholder meeting with no influence on design or implementation
- participation without recognition of rights or knowledge
- community labor contribution only

#### Relevant actors or beneficiaries

- Indigenous People
- women
- forest-dependent community

#### Scale

- Indigenous People
- women
- forest-dependent community
- local stakeholder
- restoration initiative

#### Commonly confused with

- 6K
- 9M

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 5G

**Improve equitable benefit sharing, especially towards women for forest and wetland conservation and restoration activities**

- **Scale requirement** · `mandatory`
- **Domain Other action** · `false`

#### Full description

Ensure equitable benefit sharing from forest conservation and restoration initiatives, including actions to halt deforestation and related climate- and results-based finance. Respect Indigenous Peoples' customary rights, and providing free, prior and informed consent. Strengthen territorial rights and governance to support participatory engagement and fair distribution of benefits.  Ensure fair compensation for those enduring excessive burden through appropriate mechanisms.

#### Required object

- equitable benefit sharing, especially towards women for forest and wetland conservation and restoration activities

#### Qualifying interventions

- equitable benefit-sharing mechanism
- distribution of REDD+ or conservation payments
- free, prior and informed consent
- customary-rights protection in benefit allocation
- fair compensation for conservation burdens
- women-focused benefit-sharing
- participatory territorial governance

#### Required outcomes

- fair distribution of financial and non-financial benefits
- protected customary rights
- reduced disproportionate burdens
- inclusive climate and results-based finance

#### Mandatory qualifiers

- equitable benefit sharing
- forest or wetland conservation/restoration
- women where relevant

#### Disqualifiers

- stakeholder participation with no benefit allocation
- carbon revenue retained by government or project developer only
- compensation unrelated to forest or wetland action
- benefit-sharing formula with no rights or consent safeguards

#### Relevant actors or beneficiaries

- women
- Indigenous People
- forest-dependent community

#### Scale

- women
- Indigenous People
- forest-dependent community
- conservation or restoration participant

#### Commonly confused with

- 9E
- 9J

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 5H

**Recognise, respect and protect land tenure and access and use of resources, especially for women, forest-dependent communities and Indigenous People**

- **Scale requirement** · `mandatory`
- **Domain Other action** · `false`

#### Full description

Addressing challenges related to land tenure security is essential for the success and long-term sustainability of forest management and conservation efforts, including results-based mechanisms such as REDD+.  Particular attention must be given to vulnerable and marginalized groups. All forms of tenure - public, private, communal, indigenous, customary, and informal - should be recognized and respected. In particular, Indigenous Peoples’ rights must be actively recognized through policies that support their territorial rights and governance systems.

#### Required object

- recognise, respect and protect land tenure and access and use of resources, especially for women, forest-dependent communities and Indigenous People

#### Qualifying interventions

- recognition of customary or Indigenous tenure
- forest-resource access rights
- wetland or land-use rights protection
- territorial-rights policy
- communal or informal tenure recognition
- tenure security for forest-dependent groups

#### Required outcomes

- secure access and use rights
- sustainable forest management and conservation
- long-term legitimacy of REDD+ or results-based mechanisms
- reduced marginalization

#### Mandatory qualifiers

- land tenure or resource-access rights
- forest-dependent communities, women, or Indigenous Peoples where relevant

#### Disqualifiers

- general cadastral modernization without vulnerable-group rights
- temporary access permit with no tenure security
- conservation restriction that extinguishes customary rights
- participation initiative without tenure recognition

#### Relevant actors or beneficiaries

- women
- Indigenous People
- forest-dependent community

#### Scale

- women
- Indigenous People
- forest-dependent community
- public, private, communal, customary, or informal tenure

#### Commonly confused with

- 0H
- 6L

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 5I

**Improve knowledge and understanding of trade-offs for LMIC smallholders when joining carbon markets so that they avoid forfeiting their agricultural growth potential**

- **Scale requirement** · `mandatory`
- **Domain Other action** · `false`

#### Full description

Smallholders in LMICs often operate with low productivity due to the technologies available and face limited market access, which results in low farm-gate prices. In this context, the productive value of their land may be largely underestimated. Carbon sequestration may therefore falsely appear more profitable than continued agricultural use. Without a clear understanding of these trade-offs - and without adequate knowledge of integrated production systems such as silvopastoral regimes - smallholders may be encouraged to shift land use in ways that compromise long-term agricultural income and production, thereby reinforcing existing inequalities.

#### Required object

- knowledge and understanding of trade-offs for LMIC smallholders when joining carbon markets so that they avoid forfeiting their agricultural growth potential

#### Qualifying interventions

- smallholder carbon-market literacy
- assessment of land-use opportunity costs
- advice on carbon-versus-agricultural returns
- safeguards against forfeiting productive potential
- training on integrated systems such as silvopasture
- fair carbon-contract support

#### Required outcomes

- informed smallholder decisions
- protected long-term agricultural income and growth
- avoidance of exploitative land-use shifts
- reduced inequality in carbon-market participation

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- carbon-credit promotion that omits opportunity costs
- general financial literacy
- carbon payment programme with no smallholder safeguard
- land retirement that ignores food production and future productivity

#### Relevant actors or beneficiaries

- LMIC smallholder
- farm household

#### Scale

- LMIC smallholder
- farm household
- carbon project
- agricultural land

#### Commonly confused with

*No entries in the source.*

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 5J

**Improve forest management to jointly maximize climate benefits (both mitigation and adaptation) and biodiversity, including for trees, and to minimize forest risks and disturbances such as wildfire, pests and illegal activities**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Afforestation or reforestation activities could be integrated into sustainable forest management activities, including for economic activities, and multiple targets should be balanced. In addition, integrated risk management approach could limit the risk of forest disturbances and help maintain carbon stocks. Climate change is likely to increase the probability and severity of pest attacks and fires due to increased temperature, frequent dry episodes, and potentially changed wind patterns, requiring an integrated risk management approach in managing forest ecosystem.

#### Required object

- forest management to jointly maximize climate benefits (both mitigation and adaptation) and biodiversity, including for trees, and to minimize forest risks and disturbances such as wildfire, pests and illegal activities

#### Qualifying interventions

- sustainable forest management
- integrated wildfire management
- forest pest and disease management
- control of illegal forest activities
- climate-adapted forest risk management
- multi-objective afforestation or reforestation
- biodiversity-sensitive timber management

#### Required outcomes

- maximized mitigation and adaptation benefits
- protected biodiversity and carbon stocks
- reduced wildfire, pest, and illegal-activity risk
- resilient forest ecosystems

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- timber-yield maximization only
- fire suppression with no ecosystem or climate framework
- single-objective carbon plantation
- forest protection measure better classified under 5A with no management component

#### Relevant actors or beneficiaries

- forest enterprise

#### Scale

- managed forest
- plantation
- forest landscape
- tree resource
- forest enterprise

#### Commonly confused with

- 5A
- 5C

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 5K

**Improve the utilization of sustainable wood products to replace GHG-intensive construction materials and other inputs**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

As part of a circular bioeconomy agenda, relying on well-managed forests as sources of construction materials will contribute to reduction of the GHG emissions of the rest of the economy. Importantly, forestry residues could also be a source of biochar, a promising technology for enhancing soil health and sequestrating carbon.

#### Required object

- the utilization of sustainable wood products to replace GHG-intensive construction materials and other inputs

#### Qualifying interventions

- sustainable wood construction material
- wood substitution for emissions-intensive materials
- circular forest bioeconomy
- forestry-residue biochar
- sustainable timber value-chain development

#### Required outcomes

- reduced economy-wide GHG emissions
- productive use of sustainably managed forests
- material substitution
- soil-carbon and soil-health benefits from biochar

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- wood-product expansion from unsustainable logging
- bioenergy from wood with no material substitution
- general construction decarbonization with no sustainable wood
- residue disposal with no productive use

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- construction sector
- forest value chain
- wood product
- forestry residue
- bioeconomy

#### Commonly confused with

*No entries in the source.*

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 5L

**Integrate restoration efforts into productive schemes through agroforestry, sylvopasture and paludiculture**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

68 percent of degraded land identified at the worldwide level as potentially biophysically available for restoration is considered as suited for mosaic restoration that consists in combining forests and trees with agriculture. In restored ecosystems, it is possible to combine carbon capture and preservation on the one hand and economic activities on the other through production of crops and livestock products. Alignment between restoration efforts with the development of forest value chains could be instrumental to channeling private finance and accelerating ecosystem restoration, and securing wood fibre needs to sustain the bioeconomy and generate employment and income in rural areas.

#### Required object

- restoration efforts into productive schemes through agroforestry, sylvopasture and paludiculture

#### Qualifying interventions

- agroforestry
- silvopasture
- paludiculture
- mosaic restoration
- restoration integrated with crop or livestock production
- forest-value-chain development linked to restoration

#### Required outcomes

- restoration alongside food and livelihood production
- carbon capture and ecosystem preservation
- rural employment and income
- private finance for restoration
- sustainable wood-fibre supply

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- strict conservation with no productive integration
- agricultural expansion into intact ecosystems
- plantation forestry with no restoration function
- agroforestry action with no restoration of degraded land or ecosystem

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- farm
- restored landscape
- degraded land
- peatland
- forest-agriculture mosaic

#### Commonly confused with

- 1G
- 3E
- 5C

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 5M

**Change farm policies to phase out subsidies and commodity price support for forest and wetlands-related activities**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Reforming farm policies is essential to phase out subsidies and commodity price support for production occurring largely on deforested or drained land. Policies should be reviewed across the value chain - from production to marketing and trade - to decouple agricultural production from deforestation and the degradation of forests, peatlands, and wetlands. Subsidies and incentives should instead be repurposed to promote practices that limit forest encroachment, encourage restoration, and promote sustainable activities (practices and products) compatible with the primary ecosystem functions of the restored land, such as agroforestry or paludiculture.

#### Required object

- farm policies to phase out subsidies and commodity price support for forest and wetlands-related activities

#### Qualifying interventions

- phase-out of subsidies linked to deforested or drained land
- commodity-support reform
- deforestation-free value-chain incentive
- repurposing support toward restoration
- support for agroforestry or paludiculture
- cross-value-chain policy review

#### Required outcomes

- decoupled agricultural production from deforestation and wetland degradation
- reduced forest encroachment
- restoration-compatible production
- policy alignment with ecosystem functions

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- deforestation pledge with no subsidy or price-support reform
- farm support unrelated to forest or wetland impacts
- new commodity subsidy on recently converted land
- restoration grant that leaves harmful incentives unchanged

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- farm subsidy
- commodity price support
- production, marketing, or trade policy
- forest or wetland frontier

#### Commonly confused with

*No entries in the source.*

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 5N

**Forests and Wetlands - Other ongoing or planned activities not mentioned above which you deem relevant**

- **Scale requirement** · `contextual`
- **Domain Other action** · `true`

#### Full description

Other forests and wetlands-related activities.

#### Required object

- substantive forests and wetlands intervention not covered by a more specific Roadmap Action

#### Qualifying interventions

- substantive forest or wetland intervention not covered by actions 5A–5M

#### Required outcomes

- protection, restoration, sustainable management, rights, finance, or climate benefits for forests and wetlands

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- activity already classifiable under actions 5A–5M
- general biodiversity action with no forest or wetland mechanism
- tree-related activity occurring only in urban landscapes

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- forests and wetlands domain

#### Commonly confused with

*No entries in the source.*

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `true` |
| `require_no_matching_specific_action_in_domain` | `true` |
| `specific_action_range_test_required` | `"5A–5M"` |

## Soil and Water

[6A](#6a) · [6B](#6b) · [6C](#6c) · [6D](#6d) · [6E](#6e) · [6F](#6f) · [6G](#6g) · [6H](#6h) · [6I](#6i) · [6J](#6j) · [6K](#6k) · [6L](#6l) · [6M](#6m) · [6N](#6n) · [6O](#6o)

### 6A

**Improve knowledge of soil and soil health**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Update existing soil maps, and develop new methods, including but not limited to remote sensing, in order to improve knowledge and monitor soil, carbon soil content and soil heath.

#### Required object

- knowledge of soil and soil health

#### Qualifying interventions

- soil map update
- new soil survey or mapping method
- remote sensing for soil monitoring
- soil-health information system
- soil-carbon content monitoring
- soil database or observatory

#### Required outcomes

- better knowledge of soil condition
- regular monitoring of soil health and carbon
- spatially explicit evidence for management
- updated soil information

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- land-cover mapping with no soil variables
- soil conservation practice with no knowledge or monitoring component
- one-time soil test for individual fertilizer advice only
- geological survey unrelated to agricultural soils

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- field
- farm
- landscape
- watershed
- national soil information system

#### Commonly confused with

- 0H
- 3H

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 6B

**Protect soil and water by reducing the use of chemical inputs**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

In reducing the use of chemical inputs (fertilizers, pesticides, etc.) and animal waste concentration, the risk of excessive contamination and leakage declines. Propagate alternative conservation methods in farming systems and prioritize input control in sensitive river basins and catchments. Monitor productivity and implement alternative solutions to avoid a decline in productivity on the medium term.

#### Required object

- soil and water by reducing the use of chemical inputs

#### Qualifying interventions

- reduction of chemical fertilizer or pesticide use
- control of concentrated animal waste
- input restrictions in sensitive basins
- alternative conservation method
- pollution and leakage monitoring
- transition plan preserving productivity

#### Required outcomes

- reduced soil and water contamination
- reduced nutrient or chemical leakage
- protected river basins and catchments
- maintained medium-term productivity

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- chemical-input efficiency measure with no reduction or pollution objective
- water treatment after contamination only
- organic production promotion without soil or water protection pathway
- blanket input ban with no productivity-transition plan

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- farm
- river basin
- catchment
- sensitive water body
- livestock production area

#### Commonly confused with

- 3D
- 3F

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 6C

**Change practices towards Nature-Based Solutions (NbS)**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Promote NbS in agriculture to address issues like pest control, water quality, biodiversity, and crop phenology. Apply these solutions at scale to reduce environmental pressures and achieve Land Degradation Neutrality (LDN).

#### Required object

- practices towards Nature-Based Solutions (NbS)

#### Qualifying interventions

- nature-based solution in agriculture
- ecological pest control
- vegetated buffer or wetland solution
- nature-based water-quality intervention
- biodiversity-based crop phenology support
- land-degradation-neutrality measure

#### Required outcomes

- reduced environmental pressure
- improved water quality and biodiversity
- natural pest regulation
- land degradation neutrality
- scaled ecosystem functions in agriculture

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- grey infrastructure only
- single conservation activity with no nature-based mechanism
- small demonstration with no scaling pathway
- NbS label applied to conventional engineered intervention

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- farm
- landscape
- watershed
- agricultural ecosystem

#### Commonly confused with

- 5C
- 6D
- 6E

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 6D

**Improve regenerative farm practices to preserve soil and enhance carbon in soils**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Changing farm practices on cropland and pastures can enhance soil health, biodiversity, and carbon storage in mineral soils - key for adaptation and resilience. Examples include reducing soil disturbance through low- or no-till methods, or planting perennial crops. Farmers can also adjust planting schedules or rotate crops using cover crops or double cropping instead of leaving fields fallow. Managed grazing - such as allowing livestock to graze on cover crops - supports soil regeneration. Applying compost or crop residues further enriches the soil. Additionally, innovations like biochar offer promising benefits for long-term carbon sequestration.

#### Required object

- regenerative farm practices to preserve soil and enhance carbon in soils

#### Qualifying interventions

- low- or no-till
- perennial crop establishment
- cover crop or double cropping
- managed grazing on cover crops
- compost or crop-residue application
- biochar use
- regenerative soil practice

#### Required outcomes

- improved soil health and biodiversity
- increased soil carbon storage
- greater adaptation and resilience
- reduced bare fallow and soil disturbance

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- soil mapping only
- crop-residue removal without soil-return safeguards
- conservation branding with no specified practice
- carbon payment with no regenerative practice requirement

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- cropland
- pasture
- farm
- soil-carbon programme

#### Commonly confused with

- 3H
- 6E

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 6E

**Improve Sustainable Land Management (SLM) techniques**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Implement tried and tested SLM techniques (e.g., soil erosion control, soil carbon improvement) from databases like WOCAT to support LDN targets and prevent/reduce land degradation.

#### Required object

- sustainable Land Management (SLM) techniques

#### Qualifying interventions

- sustainable land management technique
- soil erosion control
- soil-carbon improvement practice
- WOCAT-based technology adoption
- land-degradation prevention or reduction
- SLM scaling for land degradation neutrality

#### Required outcomes

- prevented or reduced land degradation
- progress toward LDN targets
- improved soil condition and productive land use
- adoption of proven SLM techniques

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- untested land intervention presented only as research
- soil practice with no land-degradation objective
- urban land management
- restoration activity with no SLM implementation

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- farm
- landscape
- degraded land
- national LDN programme

#### Commonly confused with

- 1E
- 3H
- 6D

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 6F

**Improve freshwater storage and management at river basin level**

- **Scale requirement** · `mandatory`
- **Domain Other action** · `false`

#### Full description

Manage freshwater at the river basin level to buffer against climate uncertainty. Repurpose ageing infrastructure to consider all forms of freshwater storage, both natural and built, for multiple benefits.

#### Required object

- freshwater storage and management at river basin level

#### Qualifying interventions

- river-basin water management
- natural and built freshwater storage
- repurposing of ageing water infrastructure
- multi-purpose storage planning
- climate-buffering basin operation
- integrated surface and groundwater storage

#### Required outcomes

- greater resilience to climate uncertainty
- reliable freshwater availability
- multiple social, productive, and ecosystem benefits
- coordinated basin-level management

#### Mandatory qualifiers

- freshwater storage or basin-scale water management
- river-basin or equivalent hydrological scale

#### Disqualifiers

- individual farm pond with no basin or system linkage
- new dam focused only on hydropower
- irrigation efficiency without storage management
- water supply project ignoring natural storage and basin trade-offs

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- river basin
- reservoir
- aquifer
- wetland storage
- water infrastructure

#### Commonly confused with

- 6G
- 6E

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 6G

**Improve water management and irrigation technologies**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Modernize irrigation systems to align with farmer demand for flexible and reliable water supplies and phase out flood irrigation techniques. Utilize innovative planning, design and evaluation technologies for real water savings per unit of production and reduced soil erosion or salination. This includes the adoption of drip irrigation, precision agriculture, and the reliance on digital agriculture technologies to optimize water use.

#### Required object

- water management and irrigation technologies

#### Qualifying interventions

- modern irrigation system
- phase-out of flood irrigation
- drip irrigation
- precision irrigation
- flexible and reliable water-delivery service
- water-saving planning and evaluation technology
- salinity and erosion control in irrigation

#### Required outcomes

- real water savings per unit of production
- reduced soil erosion or salinization
- higher irrigation efficiency and reliability
- water use aligned with farmer demand

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- irrigation expansion with no efficiency condition
- nominal efficiency claim without real water savings
- energy-source change only
- flood irrigation rehabilitation that perpetuates high losses

#### Relevant actors or beneficiaries

- water-user association

#### Scale

- irrigated farm
- irrigation scheme
- water-user association
- agricultural region

#### Commonly confused with

- 6F
- 6H
- 6N

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 6H

**Improve the use of remote sensing and data utilization to optimize irrigation decision and timing**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Harness remote-sensing services, weather forecast, cloud-based computing, and big data to benefit smallholder farmers. Improve decision-making through real-time environmental data dissemination. Provide open-source tool, as the FAO’s WaPOR, the portal to monitor Water Productivity through Open access of Remotely sensed derived data.

#### Required object

- the use of remote sensing and data utilization to optimize irrigation decision and timing

#### Qualifying interventions

- remote sensing for irrigation decisions
- real-time water-productivity data
- weather and cloud-based irrigation advisory
- big-data service for smallholder irrigation
- open-source water-monitoring tool
- digital dissemination of irrigation timing

#### Required outcomes

- optimized irrigation timing and decisions
- improved water productivity
- smallholder access to real-time environmental data
- more efficient water use

#### Mandatory qualifiers

- remote sensing or data utilization
- irrigation decisions or timing

#### Disqualifiers

- remote sensing for land mapping only
- closed proprietary tool inaccessible to intended smallholders
- general weather forecast with no irrigation decision support
- irrigation hardware with no data-utilization component

#### Relevant actors or beneficiaries

- smallholder

#### Scale

- smallholder
- irrigated farm
- water manager
- digital advisory platform

#### Commonly confused with

- 3I
- 6G

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 6I

**Change the investment focus towards smart rainfed systems**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Smart rainfed systems should be prioritised in contexts where irrigation potential is limited or entails high trade-offs.

#### Required object

- the investment focus towards smart rainfed systems

#### Qualifying interventions

- investment in smart rainfed agriculture
- rainwater harvesting for rainfed systems
- soil-moisture conservation
- drought-resilient rainfed technology
- reorientation away from high-trade-off irrigation

#### Required outcomes

- higher productivity and resilience in rainfed systems
- lower irrigation trade-offs
- better use of rainfall
- context-appropriate water investment

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- irrigation expansion in water-scarce areas
- generic climate-smart agriculture with no rainfed focus
- rainfed crop subsidy without water-management or resilience measure
- irrigation technology programme

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- rainfed farm
- dryland
- region with limited irrigation potential

#### Commonly confused with

*No entries in the source.*

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 6J

**Change energy sources for irrigation systems**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

As a major source of energy demand linked to agrifood systems, irrigation should be prioritized when adopting cleaner sources of energy (e.g., solar panel for small scale irrigation projects for smallholders).

#### Required object

- energy sources for irrigation systems

#### Qualifying interventions

- solar-powered irrigation
- renewable-powered water pumping
- clean-energy conversion of irrigation
- smallholder clean irrigation-energy project
- replacement of diesel or fossil pumping

#### Required outcomes

- lower irrigation-related emissions
- cleaner energy use
- reduced energy costs or dependence
- renewable energy access for irrigation

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- solar farm unrelated to irrigation
- irrigation efficiency with unchanged energy source
- grid expansion with no clean-energy requirement
- renewable pumping that drives unsustainable groundwater extraction without safeguards

#### Relevant actors or beneficiaries

- smallholder farm

#### Scale

- irrigation system
- water pump
- smallholder farm
- irrigation scheme

#### Commonly confused with

*No entries in the source.*

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 6K

**Improve inclusive governance for land and water, and collaborative decision-making**

- **Scale requirement** · `mandatory`
- **Domain Other action** · `false`

#### Full description

Establish inclusive governance models that recognize both customary and statutory land and water rights. Encourage hybrid legal systems for equitable water and land tenure regimes. Foster collaboration across institutions, sectors and scales to leverage diverse stakeholder knowledge for realistic, innovative and equitable trade-offs.

#### Required object

- inclusive governance for land and water, and collaborative decision-making

#### Qualifying interventions

- inclusive land and water governance
- recognition of customary and statutory rights
- hybrid legal tenure system
- collaborative water and land decision-making
- cross-institutional and cross-scale governance
- participatory trade-off negotiation

#### Required outcomes

- equitable tenure and resource allocation
- realistic and innovative trade-offs
- use of diverse stakeholder knowledge
- reduced conflict and improved legitimacy

#### Mandatory qualifiers

- inclusive governance
- land and/or water decision-making

#### Disqualifiers

- top-down allocation with no participation
- consultation without rights recognition
- land or water governance reform limited to administrative efficiency
- single-sector plan with no collaborative decision-making

#### Relevant actors or beneficiaries

- community
- government institution

#### Scale

- community
- customary authority
- government institution
- watershed
- landscape
- multiple governance levels

#### Commonly confused with

- 5F
- 6M

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 6L

**Protect land rights, especially for women**

- **Scale requirement** · `mandatory`
- **Domain Other action** · `false`

#### Full description

At both individual and community levels, securing land rights for vulnerable groups - especially women, youth, and Indigenous Peoples - is essential to addressing persistent inequalities in access and ownership. Strengthening these rights not only promotes social equity but also enables long-term investments in land stewardship. It is also important to develop the long-term valuation of soils as economic assets, including their carbon content, and to promote their use as potential collateral. This can help align economic and financial incentives with sustainable land management practices.

#### Required object

- land rights, especially for women

#### Qualifying interventions

- legal protection of women's land rights
- secure communal or individual tenure
- youth or Indigenous land-rights measure
- land-title or inheritance reform
- soil-value recognition in land assets
- use of land or soil value as collateral with safeguards

#### Required outcomes

- reduced inequality in land access and ownership
- secure long-term stewardship investment
- greater access to finance
- recognition of soil and carbon value

#### Mandatory qualifiers

- land rights
- women where relevant

#### Disqualifiers

- general cadastral reform with no vulnerable-group focus
- temporary land access with no rights security
- credit programme using land as collateral without tenure protection
- land redistribution unrelated to stewardship or rights

#### Relevant actors or beneficiaries

- youth
- Indigenous People
- community
- financial institution

#### Scale

- woman
- youth
- Indigenous People
- community
- landholder
- financial institution

#### Commonly confused with

- 5H
- 9A

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 6M

**Improve the coherence of policies across sectors and levels of government to address land- and water-related objectives and ecosystems**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Decisions made in sectors such as agriculture, environment, finance and planning should consider their impacts on natural resources, including land, water and ecosystems. Improved intersectoral coordination  can help identify overlaps, address trade-offs and improve performance across multiple levels of governments. Strengthening coordination also reduces inefficiencies and costs. It clarifies lines of authority in case of conflict and helps define who is accountable for decisions and actions.

#### Required object

- the coherence of policies across sectors and levels of government to address land- and water-related objectives and ecosystems

#### Qualifying interventions

- intersectoral land and water policy coordination
- vertical coordination across government levels
- policy-coherence review
- cross-sector trade-off assessment
- clarification of institutional authority
- shared accountability mechanism

#### Required outcomes

- coherent land, water, and ecosystem decisions
- reduced policy overlap and inefficiency
- managed trade-offs
- clear accountability and conflict resolution

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- single-sector land or water plan
- informal coordination with no mechanism or accountability
- project-level stakeholder consultation
- policy statement that does not assess cross-sector impacts

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- agriculture
- environment
- finance
- planning
- national and subnational government

#### Commonly confused with

- 9I
- 9M

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 6N

**Change water-pricing policies and subsidies for irrigation or energy for irrigation**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Existing water-pricing policies in agriculture - or the absence of them - contribute to the overutilization of resources. Similarly, low-cost energy for pumping encourages inefficient irrigation practices, leading to unnecessary consumption of water and energy, and increased greenhouse gas emissions. To address these inefficiencies, existing subsidies should be redirected. Priority should be given to investments in modern infrastructure, the promotion and adoption of water-saving practices, and soil enhancement methods. This includes mechanisms such as payments for carbon stored in soils, which can align financial incentives with sustainable resource use.

#### Required object

- water-pricing policies and subsidies for irrigation or energy for irrigation

#### Qualifying interventions

- water-pricing reform
- irrigation subsidy reform
- energy-subsidy reform for pumping
- redirection of subsidies to modern infrastructure
- incentive for water-saving practice
- soil-carbon payment linked to sustainable resource use

#### Required outcomes

- reduced overuse of water and energy
- lower irrigation emissions
- adoption of water-saving and soil-enhancing practices
- better alignment of prices with resource scarcity

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- tariff increase solely for revenue
- irrigation subsidy expansion with no efficiency condition
- water pricing unrelated to agriculture
- soil-carbon payment with no link to water or resource-use reform

#### Relevant actors or beneficiaries

- farmer

#### Scale

- irrigated agriculture
- water tariff
- energy tariff
- subsidy scheme
- farmer

#### Commonly confused with

- 4H
- 9I

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 6O

**Soil and Water - Other ongoing or planned activities not mentioned above which you deem relevant**

- **Scale requirement** · `contextual`
- **Domain Other action** · `true`

#### Full description

Other soil and water-related activities.

#### Required object

- substantive soil and water intervention not covered by a more specific Roadmap Action

#### Qualifying interventions

- substantive soil or water intervention not covered by actions 6A–6N

#### Required outcomes

- improved soil health, water security, land stewardship, resource efficiency, rights, or governance

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- activity already classifiable under actions 6A–6N
- general environmental action with no soil or water mechanism
- urban water or sanitation action unrelated to agrifood systems

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- soil and water domain

#### Commonly confused with

*No entries in the source.*

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `true` |
| `require_no_matching_specific_action_in_domain` | `true` |
| `specific_action_range_test_required` | `"6A–6N"` |

## Food Loss and Waste

[7A](#7a) · [7B](#7b) · [7C](#7c) · [7D](#7d) · [7E](#7e) · [7F](#7f) · [7G](#7g) · [7H](#7h) · [7I](#7i) · [7J](#7j)

### 7A

**Protect food through the use of improved technologies and enhanced storage facilities with limited GHG footprint**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Reducing food loss and emissions, and protecting food, requires the deployment of improved technologies and enhanced storage facilities with a limited GHG footprint. For example, innovative cold storage solutions and low-scale storage options tailored for smallholders can be deployed. Investments should prioritize sustainable cooling systems powered by renewable energy to prevent spoilage without increasing emissions. Additionally, the optimal use of F-gases must be considered, as they contribute to global warming and constitute a rapidly growing source of GHG emissions due to increasing demand for cooling in response to climate-related volatility in agricultural primary production.

#### Required object

- food through the use of improved technologies and enhanced storage facilities with limited GHG footprint

#### Qualifying interventions

- improved food storage facility
- low-emission cold storage
- smallholder-scale storage technology
- renewable-powered cooling
- spoilage-prevention technology
- low-GWP refrigerant or F-gas management

#### Required outcomes

- reduced food loss and spoilage
- protected food quality and safety
- limited storage-related GHG emissions
- climate-resilient post-harvest storage

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- storage expansion powered by high-emission energy with no mitigation plan
- general logistics infrastructure with no food-loss function
- food processing technology unrelated to storage
- cold-chain growth ignoring refrigerant emissions

#### Relevant actors or beneficiaries

- smallholder

#### Scale

- farm
- smallholder
- warehouse
- cold chain
- food supply chain

#### Commonly confused with

- 7B
- 8B

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 7B

**Improve food production, harvesting, and distribution practices**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Production, harvesting, and distribution practices should be improved to prevent damage or contamination of food products - for instance  from aflatoxins - considering this can lead to food being discarded based on qualitative criteria. Climate change, with its associated increases in humidity and temperature levels, heightens the risk of contamination, spoilage, and damage, making specific adaptation investments increasingly necessary in the most affected regions.

#### Required object

- food production, harvesting, and distribution practices

#### Qualifying interventions

- improved harvesting practice
- damage-prevention production practice
- contamination control
- aflatoxin prevention
- climate-adapted distribution practice
- post-harvest handling improvement

#### Required outcomes

- reduced qualitative and quantitative food loss
- less contamination and spoilage
- safer food
- adaptation to humidity and heat risks

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- yield increase with no loss-prevention measure
- food safety inspection only after contamination
- storage infrastructure better classified under 7A
- consumer food-waste action

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- farm
- harvest
- handling stage
- distribution
- climate-vulnerable region

#### Commonly confused with

- 7A
- 7F

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 7C

**Improve the determination of optimal public procurement and public stock programs**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Determining optimal public procurement and stock programs is essential to avoid unnecessary reserves that may lead to losses. Leveraging trade - both domestic and international - can help reduce the need to store large quantities of food, improving efficiency and minimizing waste.

#### Required object

- the determination of optimal public procurement and public stock programs

#### Qualifying interventions

- optimization of public food procurement volume
- public-stock sizing and rotation
- strategic reserve management
- trade-enabled reduction of excessive stocks
- public procurement and stock-loss monitoring

#### Required outcomes

- avoided excess reserves and spoilage
- efficient food-stock management
- reduced public-sector food losses
- maintained food-security function with lower waste

#### Mandatory qualifiers

- public procurement or public stock programme design
- food-loss/waste, nutrition, resilience, or optimal stock-management objective

#### Disqualifiers

- school or institutional procurement focused on meal quality
- public purchase quota with no stock-loss concern
- private warehouse management
- trade policy unrelated to stock optimization

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- public procurement agency
- strategic reserve
- national or subnational stock programme

#### Commonly confused with

- 4G
- 7D

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 7D

**Improve coordinated investments between private and public actors for increased investments in the food supply chain**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Foster partnerships between public and private sectors to invest in infrastructure, logistics, and technology innovations that streamline the supply chain and minimize losses. Adjusting regulations and standards on food products could also reduce the amount of losses and waste. International trade cooperation or free trade agreements can help in moving perishable food products across borders faster, minimizing losses. Locally, joint efforts by the private sectors and food banks could help minimizing food waste and address social needs.

#### Required object

- coordinated investments between private and public actors for increased investments in the food supply chain

#### Qualifying interventions

- public-private supply-chain investment
- food logistics infrastructure partnership
- technology investment to reduce losses
- regulatory or standards adjustment reducing waste
- trade-facilitation for perishables
- food-bank partnership

#### Required outcomes

- greater investment in loss-reducing supply chains
- faster movement of perishable foods
- reduced losses and waste
- social redistribution of surplus food

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- generic PPP with no food-loss objective
- infrastructure investment that expands capacity but not loss reduction
- food-bank donation campaign with no coordination or system measure
- regulatory reform unrelated to product losses or waste

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- food supply chain
- public agency
- private company
- cross-border trade
- food bank

#### Commonly confused with

- 9J

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 7E

**Improve the dissemination of information on food loss and waste**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Provide consumers and suppliers with information on options for reducing food losses or waste. This has proven to be cost-effective for policymakers.

#### Required object

- the dissemination of information on food loss and waste

#### Qualifying interventions

- consumer information on food waste reduction
- supplier guidance on loss prevention
- date-label education
- food storage and use guidance
- public awareness campaign on FLW
- business information platform for loss-reduction options

#### Required outcomes

- greater knowledge of loss- and waste-reduction options
- behavior or practice change
- cost-effective reduction of food loss and waste

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- general nutrition campaign
- data collection with no dissemination
- technical training limited to production practices
- awareness message with no practical FLW-reduction options

#### Relevant actors or beneficiaries

- consumer
- household

#### Scale

- consumer
- supplier
- retailer
- food-service operator
- household

#### Commonly confused with

- 4B
- 7H

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 7F

**Improve the targeting of food supply chain interventions to focus on high-loss areas (locations and commodities) through a nutrition and GHG lens**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Interventions should be directed toward points in the food supply chain where losses or waste are highest, particularly when assessed through a nutrition and environmental lens. Priority should be given to specific value chains - such as fresh fruits and vegetables, or fish and meat. In high-income countries, targeting later stages of the supply chain can maximize GHG savings, while in low-income countries, early-stage interventions are more likely to actively support food security and nutrition outcomes.

#### Required object

- the targeting of food supply chain interventions to focus on high-loss areas (locations and commodities) through a nutrition and GHG lens

#### Qualifying interventions

- food-loss hotspot assessment
- commodity-specific FLW targeting
- location-specific supply-chain intervention
- nutrition-weighted loss prioritization
- GHG-weighted waste prioritization
- stage-specific intervention by country-income context

#### Required outcomes

- resources directed to highest-loss or highest-impact areas
- greater nutrition benefits
- greater GHG savings
- improved food security in low-income contexts

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- uniform nationwide intervention with no hotspot analysis
- FLW target with no prioritization criteria
- GHG-only targeting that ignores food and nutrition relevance
- nutrition programme with no food-loss or waste focus

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- commodity value chain
- supply-chain stage
- location
- high- or low-income country context

#### Commonly confused with

- 0L
- 7B

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 7G

**Change pricing mechanisms through public policies to avoid incentivizing food waste**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Public policies that affect food prices can influence incentives for consumers and producers to avoid food waste. Artificially low prices, through subsidies, may encourage waste. Similarly, lack of pricing for the externalities associated with landfill emissions tends to favor food waste.

#### Required object

- pricing mechanisms through public policies to avoid incentivizing food waste

#### Qualifying interventions

- reform of food-price subsidy
- pricing of landfill emissions
- externality-based waste charge
- pay-as-you-throw or disposal pricing for food waste
- producer or consumer incentive against waste

#### Required outcomes

- reduced financial incentive to waste food
- internalized landfill and disposal externalities
- more efficient food use
- lower food waste

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- food tax aimed only at nutrition
- general waste fee with no food-waste component
- price support reform unrelated to waste
- awareness campaign without a pricing mechanism

#### Relevant actors or beneficiaries

- consumer
- producer

#### Scale

- consumer
- producer
- retailer
- landfill
- national or local pricing policy

#### Commonly confused with

- 4H
- 4I

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 7H

**Change consumer behavior regarding portion size and nudge towards responsible decisions by food sellers and consumers**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

To reduce food waste in food services (restaurants, canteens, etc.) or at social events, more adequate food portions tailored to individual needs should be designed.

#### Required object

- consumer behavior regarding portion size and nudge towards responsible decisions by food sellers and consumers

#### Qualifying interventions

- portion-size standard or option
- smaller default serving
- food-service nudge
- consumer prompt for responsible ordering
- event catering waste-reduction design
- restaurant or canteen portion customization

#### Required outcomes

- reduced plate waste
- portion size aligned with individual needs
- responsible seller and consumer decisions
- lower food-service waste

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- nutrition portion guidance with no waste objective
- household food storage campaign
- mandatory calorie label only
- producer-side food-loss intervention

#### Relevant actors or beneficiaries

- consumer

#### Scale

- restaurant
- canteen
- social event
- food-service seller
- consumer

#### Commonly confused with

- 4D
- 7E

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 7I

**Improve the circular economy for agrifood systems**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

A stronger circular economy in agrifood system would ensure that the fraction of food that could not be consumed by humans is redirected for productive uses, such as animal feed, energy generation or other industrial applications.

#### Required object

- the circular economy for agrifood systems

#### Qualifying interventions

- surplus or inedible food valorization
- food by-product use as animal feed
- food-waste energy generation
- industrial use of food residues
- hierarchical circular-use system
- organic-resource recovery

#### Required outcomes

- productive use of food not consumed by humans
- reduced landfill disposal
- resource recovery
- feed, energy, or industrial co-products
- circular agrifood system

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- edible food diverted away from human consumption without justification
- recycling unrelated to food biomass
- waste incineration with no productive recovery
- circular-economy strategy with no agrifood application

#### Relevant actors or beneficiaries

- food processor
- household or municipal organic stream

#### Scale

- food processor
- retailer
- household or municipal organic stream
- animal-feed system
- energy or industrial facility

#### Commonly confused with

- 3G
- 8G
- 8L

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 7J

**Food Loss and Waste - Other ongoing or planned activities not mentioned above which you deem relevant**

- **Scale requirement** · `contextual`
- **Domain Other action** · `true`

#### Full description

Other food loss and waste-related activities.

#### Required object

- substantive food loss and waste intervention not covered by a more specific Roadmap Action

#### Qualifying interventions

- substantive food-loss or food-waste intervention not covered by actions 7A–7I

#### Required outcomes

- reduced food loss or waste, lower associated emissions, improved food security, or circular resource use

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- activity already classifiable under actions 7A–7I
- general waste-management action with no food component
- production-efficiency action with no food-loss pathway

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- food loss and waste domain

#### Commonly confused with

*No entries in the source.*

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `true` |
| `require_no_matching_specific_action_in_domain` | `true` |
| `specific_action_range_test_required` | `"7A–7I"` |

## Clean Energy

[8A](#8a) · [8B](#8b) · [8C](#8c) · [8D](#8d) · [8E](#8e) · [8F](#8f) · [8G](#8g) · [8H](#8h) · [8I](#8i) · [8J](#8j) · [8K](#8k) · [8L](#8l) · [8M](#8m) · [8N](#8n) · [8O](#8o) · [8P](#8p) · [8Q](#8q) · [8R](#8r)

### 8A

**Replace traditional use of biomass with modern energy alternatives**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Transitioning away from traditional biomass use - particularly in inefficient cookstoves - requires the adoption of modern energy alternatives. Efforts should focus on supporting transitions in developing economies, where inefficient traditional biomass remains prevalent for cooking. In the Net Zero Emissions (NZE) scenario, traditional use of biomass is expected to be fully phased out by 2030.

#### Required object

- traditional use of biomass with modern energy alternatives

#### Qualifying interventions

- replacement of traditional biomass cooking
- clean-cooking programme
- modern cookstove and fuel adoption
- transition to electricity, LPG, biogas, ethanol, or other modern energy
- phase-out of inefficient traditional biomass

#### Required outcomes

- universal access to modern cooking energy
- reduced household air pollution
- lower reliance on inefficient biomass
- reduced deforestation and emissions
- full phase-out of traditional biomass use

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- improved traditional biomass stove with no pathway to modern energy
- industrial biomass use
- general electrification with no cooking component
- biomass supply expansion that perpetuates inefficient household use

#### Relevant actors or beneficiaries

- household
- rural community

#### Scale

- household
- rural community
- developing economy
- cooking-energy system

#### Commonly confused with

- 8N

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 8B

**Improve the efficiency of energy use in agrifood systems, at least to the average of the wider economy**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

The NZE scenario relies heavily on energy efficiency gains. It is essential that all components of agrifood systems follow suit. This includes modernizing equipment - from fishing fleets to cold storage units - and adopting energy-saving practices, such as drip irrigation. Clean transportation solutions should be promoted with electric- or biomass-powered trucks for short distances, and rail for medium distances. Reliance on aviation should be minimized, including in global value chains. At the consumer level, better practices should be embraced, such as using a pressure cooker for pulses.

#### Required object

- the efficiency of energy use in agrifood systems, at least to the average of the wider economy

#### Qualifying interventions

- energy-efficient agrifood equipment
- modernization of fishing fleet or cold storage
- energy-saving irrigation such as drip systems
- electric or biomass-powered short-haul transport
- rail substitution for medium-distance freight
- reduced aviation reliance
- consumer energy-saving cooking practice

#### Required outcomes

- agrifood energy efficiency at least equal to wider-economy performance
- lower energy demand and emissions
- more efficient production, storage, transport, and consumption
- reduced fossil-energy intensity

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- renewable energy supply with no efficiency gain
- general economy-wide efficiency measure with no agrifood application
- equipment replacement that increases capacity but not efficiency
- transport infrastructure with no low-carbon or modal-shift condition

#### Relevant actors or beneficiaries

- fishery
- processor
- consumer

#### Scale

- farm
- fishery
- processor
- cold chain
- transport
- consumer
- whole agrifood system

#### Commonly confused with

- 8L

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 8C

**Improve Infrastructure to facilitate integration and distribution of bioenergy**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Deploying bioenergy requires improved infrastructure to enable its integration and distribution. Compatibility with existing natural gas and industrial systems should be leveraged to support this transition.

#### Required object

- infrastructure to facilitate integration and distribution of bioenergy

#### Qualifying interventions

- bioenergy distribution network
- biogas grid injection infrastructure
- biofuel storage and transport infrastructure
- connection of bioenergy plants to gas or industrial systems
- compatible upgrading of pipelines or terminals
- bioenergy integration infrastructure

#### Required outcomes

- reliable integration and distribution of bioenergy
- compatibility with existing energy systems
- scaled deployment and market access for bioenergy

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- bioenergy production plant with no distribution or integration infrastructure
- general grid expansion for electricity
- feedstock collection better classified under 8G
- fossil-gas infrastructure with no bioenergy compatibility

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- energy network
- natural gas system
- industrial system
- bioenergy plant
- regional or national infrastructure

#### Commonly confused with

- 8E

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 8D

**Improve bioenergy production units with carbon capture and storage**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Bioenergy with Carbon Capture and Storage (BECCS) is a process that captures and stores CO2 from biomass conversion processes or direct burning of biomass to generate energy. This process helps remove CO2 from the atmosphere and is an important technology for decarbonizing sectors such as heavy industry, aviation and trucking in the NZE Scenario. Current installed or projected capacities are lagging far behind what is needed in the NZE scenario.

#### Required object

- bioenergy production units with carbon capture and storage

#### Qualifying interventions

- bioenergy with carbon capture and storage
- carbon capture at biomass conversion plant
- CO2 transport and geological storage for bioenergy
- BECCS demonstration or deployment
- negative-emissions bioenergy facility

#### Required outcomes

- net removal of CO2 from the atmosphere
- decarbonization of hard-to-abate sectors
- scaled BECCS capacity
- permanent storage of captured biogenic CO2

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- conventional CCS on fossil energy only
- bioenergy plant without carbon capture
- forest carbon sequestration
- carbon capture utilization without credible permanent storage or net-removal accounting

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- bioenergy plant
- biomass combustion or conversion
- industrial cluster
- aviation, trucking, or heavy-industry fuel pathway

#### Commonly confused with

- 8J

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 8E

**Improve long-term planning for bioenergy use and adopt a performance-based approach**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Set clear long-term targets for adoption and integration of bioenergy into the energy mix, providing a roadmap for consistent progress towards clean energy objectives. Monitor implementation of this planning and revise targets based on the sector’s actual performance, including the evolution of agricultural productivity.

#### Required object

- long-term planning for bioenergy use and adopt a performance-based approach

#### Qualifying interventions

- long-term bioenergy target
- bioenergy roadmap
- energy-mix integration plan
- performance-based bioenergy policy
- periodic monitoring and target revision
- planning linked to agricultural productivity and feedstock availability

#### Required outcomes

- consistent progress toward clean-energy objectives
- adaptive bioenergy deployment
- alignment with actual sector performance
- avoidance of rigid or unrealistic targets

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- short-term production quota with no review mechanism
- general renewable-energy target with no bioenergy component
- bioenergy subsidy not linked to long-term planning
- fixed target that ignores agricultural productivity or implementation performance

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- national energy plan
- bioenergy sector
- energy mix
- multi-year implementation framework

#### Commonly confused with

- 8F

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 8F

**Improve management of liquid biofuel demand during the transition period**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

The IEA roadmap assumes a strong growth in liquid biofuel production, mostly for consumption by the transport sector in developing economies but also for export to advanced economies in the next decade, before it starts to be phased out. Liquid biofuel’s share of the total demand for liquid transport fuel is expected to increase from almost 4 percent today to over 10 percent by 2030. This rapid and large-scale increase could lead to major competition between food, feed and energy use if there is no attendant increase in production of biomass crops and reduction in food losses. In addition, such an increase will be driven by strong policy incentives and could contribute to increased food price volatility if the policies in place are too rigid.

#### Required object

- management of liquid biofuel demand during the transition period

#### Qualifying interventions

- liquid-biofuel demand management
- flexible blending mandate
- food-feed-fuel safeguard
- biofuel policy adjustment based on biomass supply
- transition-period import or export management
- monitoring of biofuel-driven food-price volatility

#### Required outcomes

- managed growth of liquid biofuels
- reduced competition with food and feed
- lower food-price volatility
- orderly transition and eventual phase-down where appropriate

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- biofuel production expansion with no demand-side or food-security safeguard
- permanent rigid blending mandate
- general fuel-price policy
- sustainable feedstock action better classified under 8G

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- transport fuel market
- biofuel mandate
- developing or advanced economy
- international biofuel trade

#### Commonly confused with

- 8E

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 8G

**Change bioenergy feedstocks to sustainable inputs and improve waste and residue collection**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Encourage the use of sustainable feedstocks for bioenergy production, focusing on agricultural and forestry residues, waste materials, and non-food-based crops grown on marginal lands. Improved data, coordination, and business models can support efforts to collect dispersed feedstock residues. Unused residue oils, fats and grease could be directed towards biofuel production and support the development of commercial biodiesel and renewable diesel production technologies. Locating facilities close to supply sources can further facilitate collection.

#### Required object

- bioenergy feedstocks to sustainable inputs and improve waste and residue collection

#### Qualifying interventions

- agricultural or forestry residue feedstock
- waste-based bioenergy feedstock
- non-food crop on marginal land
- used oil, fat, or grease collection
- residue aggregation and logistics
- facility siting near feedstock supply
- business model for dispersed feedstock collection

#### Required outcomes

- sustainable bioenergy feedstock supply
- reduced food-feed-fuel competition
- greater use of wastes and residues
- commercial biodiesel or renewable-diesel development
- lower collection costs and leakage

#### Mandatory qualifiers

- sustainable bioenergy feedstocks and/or waste-residue collection logistics
- bioenergy use or production

#### Disqualifiers

- food crop expansion on productive land
- residue removal without soil or biodiversity safeguards
- bioenergy infrastructure with no feedstock sustainability criterion
- general waste collection unrelated to energy use

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- farm residue
- forestry residue
- municipal or industrial waste
- marginal land
- biofuel facility

#### Commonly confused with

- 3G
- 7I
- 8L

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 8H

**Improve the production, productivity, and sustainability of short-rotation woody energy crops**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

This feedstock is assumed in the NZE Scenario to enable a steadily growing share of bioenergy supply, providing just under 40 EJ of bioenergy in 2050. Such crops are cultivated on cropland previously used for conventional biofuels, pastureland and marginal lands and can produce twice as much bioenergy per hectare as many conventional bioenergy crops.

#### Required object

- the production, productivity, and sustainability of short-rotation woody energy crops

#### Qualifying interventions

- short-rotation woody energy crop
- high-yield energy plantation
- productivity improvement for woody energy crops
- sustainable management of energy-crop land
- conversion of former conventional-biofuel cropland or suitable marginal land

#### Required outcomes

- higher bioenergy yield per hectare
- sustainable growth of woody feedstock supply
- reduced land pressure relative to lower-yield feedstocks
- climate-compatible production

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- plantation on intact forest or high-biodiversity land
- conventional timber plantation with no energy purpose
- food-crop displacement without land-use safeguards
- woody biomass collection from natural forests without sustainable management

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- cropland
- pastureland where appropriate
- marginal land
- energy plantation
- bioenergy supply chain

#### Commonly confused with

*No entries in the source.*

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 8I

**Improve agroforestry systems to supply modern bioenergy**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Beyond dedicating short-rotation woody energy crops to modern bioenergy production, sustainably managed forest plantations should also contribute to feedstock supply. Agroforestry systems that integrate tree planting with agricultural production offer an additional pathway.

#### Required object

- agroforestry systems to supply modern bioenergy

#### Qualifying interventions

- agroforestry for bioenergy feedstock
- tree planting integrated with agricultural production
- sustainably managed forest plantation supplying modern bioenergy
- farm woodlot or multipurpose tree-energy system

#### Required outcomes

- modern bioenergy supply
- co-production of agricultural goods and woody feedstock
- sustainable forest and farm management
- diversified farm income and resilience

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- agroforestry with no bioenergy supply pathway
- natural-forest harvesting for fuel
- standalone energy plantation with no agricultural integration
- traditional household fuelwood collection

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- farm
- agroforestry system
- forest plantation
- rural landscape
- bioenergy value chain

#### Commonly confused with

- 5L
- 8O

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 8J

**Improve the life-cycle emissions balance of biofuels and bioenergy pathways**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Life-cycle emissions from biofuels and bioenergy can be reduced through the adoption of CCUS technologies and improvements in facilities. Accounting for the full life-cycle carbon intensities of various feedstocks - including carbon-sequestration in soils - can help reduce GHG emissions per liter of biofuel produced.

#### Required object

- the life-cycle emissions balance of biofuels and bioenergy pathways

#### Qualifying interventions

- life-cycle carbon accounting for biofuels
- facility efficiency improvement
- CCUS in biofuel or bioenergy pathways
- feedstock carbon-intensity standard
- soil-carbon sequestration accounting
- low-carbon fuel standard based on full life cycle

#### Required outcomes

- lower GHG emissions per unit of biofuel or bioenergy
- credible comparison of feedstock pathways
- inclusion of upstream, processing, and land-based emissions and removals
- continuous facility improvement

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- tailpipe emissions accounting only
- renewable label based solely on biogenic origin
- production-volume target with no carbon-intensity criterion
- carbon capture project not linked to bioenergy life-cycle emissions

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- feedstock
- biofuel plant
- bioenergy pathway
- fuel standard
- full supply chain

#### Commonly confused with

- 8D
- 8M

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 8K

**Improve methane capture and biogas generation from livestock production units**

- **Scale requirement** · `mandatory`
- **Domain Other action** · `false`

#### Full description

Methane emissions from livestock production units can be captured and converted into biogas, contributing to renewable energy generation. This process not only reduces GHG emissions from livestock production but also supports circular energy systems through improved waste management and infrastructure.

#### Required object

- methane capture and biogas generation from livestock production units

#### Qualifying interventions

- anaerobic digestion of manure
- methane capture at livestock facility
- biogas generation from livestock waste
- slaughterhouse-waste biogas
- biogas collection and use infrastructure
- digestate or biofertilizer integration

#### Required outcomes

- reduced livestock methane emissions
- renewable energy generation
- improved manure and waste management
- circular energy system

#### Mandatory qualifiers

- methane capture
- biogas generation
- livestock production units or livestock waste

#### Disqualifiers

- general livestock waste management with no methane capture or energy use
- landfill gas project
- crop-residue bioenergy
- biogas programme with no livestock-production source

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- livestock farm
- feedlot
- dairy
- slaughterhouse
- biogas facility

#### Commonly confused with

- 1G
- 7I
- 8L

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 8L

**Improve energy saving in primary food production units through a circular approach including a close-loop system**

- **Scale requirement** · `mandatory`
- **Domain Other action** · `false`

#### Full description

Closed-loop systems in aquaculture, crop, and livestock production - including insect farming - can significantly reduce energy use by reusing inputs and minimizing waste. These systems are particularly relevant in urban settings when they combine energy savings with land-efficient solutions like hydroponics, aquaponics, and aeroponics. Their adoption can also enhance resilience to climate shocks.

#### Required object

- energy saving in primary food production units through a circular approach including a close-loop system

#### Qualifying interventions

- closed-loop aquaculture system
- closed-loop crop or livestock production
- recirculating input and waste system
- energy-efficient hydroponics, aquaponics, or aeroponics
- insect-farming loop
- urban land- and energy-efficient production system

#### Required outcomes

- lower energy use
- reused inputs and minimized waste
- climate resilience
- land-efficient urban food production
- circular primary production

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- general recycling outside primary food production
- hydroponics expansion with no energy or closed-loop criterion
- renewable energy supply without circular production
- industrial food processing loop

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- farm
- aquaculture unit
- livestock unit
- insect farm
- urban production system

#### Commonly confused with

- 7I
- 8B
- 8K

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 8M

**Protect the environment from side-effects of bioenergy growth through regulatory standards**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Stringent sustainability criteria and standards for bioenergy production should be developed and effectively enforced to ensure environmental protection. These should place strong emphasis on responsible sourcing and production practices. Land conversion for forestry plantations and woody energy crops should also be tightly controlled to avoid land-use conflicts.

#### Required object

- the environment from side-effects of bioenergy growth through regulatory standards

#### Qualifying interventions

- bioenergy sustainability standard
- responsible feedstock-sourcing rule
- land-conversion control for energy crops or forestry plantations
- environmental certification
- regulatory enforcement of bioenergy criteria
- biodiversity, water, or land-use safeguard

#### Required outcomes

- prevented environmental side effects
- reduced land-use conflict
- responsible sourcing and production
- protected ecosystems and communities

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- voluntary aspiration with no standard or enforcement
- general renewable-energy regulation with no bioenergy safeguards
- production incentive without environmental conditions
- standard focused only on fuel quality or technical safety

#### Relevant actors or beneficiaries

- bioenergy producer

#### Scale

- bioenergy producer
- feedstock supplier
- energy plantation
- regulatory system
- landscape

#### Commonly confused with

- 8J

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 8N

**Shift energy use by food producers, in particular small-scale producers, towards renewable energy**

- **Scale requirement** · `mandatory`
- **Domain Other action** · `false`

#### Full description

Rather than targeting the entire food value chain to stimulate market creation, this action should prioritize reducing food loss and waste through improved storage solutions such as drying and cold storage. For instance, solar-powered irrigation or solar-panel-based cold storage could be developed. In coastal areas, relying on wind turbines, biomass-based solutions, and battery systems could be particularly relevant. Small-scale fisheries and aquaculture units, along with their downstream value chains, present significant opportunities for decarbonization.

#### Required object

- energy use by food producers, in particular small-scale producers, towards renewable energy

#### Qualifying interventions

- renewable energy for small-scale food producers
- solar irrigation
- solar-powered cold storage
- wind, biomass, or battery systems for coastal production
- clean energy for small-scale fisheries or aquaculture
- decarbonization of producer and downstream operations
- renewable-powered drying or storage

#### Required outcomes

- reduced food loss and waste
- lower producer emissions
- improved energy access and reliability
- greater small-producer productivity and resilience

#### Mandatory qualifiers

- food producers, especially small-scale producers
- shift to renewable energy

#### Disqualifiers

- utility-scale renewable project with no food-producer linkage
- energy access for households only
- cold storage with fossil energy and no transition plan
- renewable energy for large industry only

#### Relevant actors or beneficiaries

- small-scale farmer
- fisher
- rural or coastal community

#### Scale

- small-scale farmer
- fisher
- aquaculture unit
- rural or coastal community
- downstream value chain

#### Commonly confused with

- 8A
- 8J

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 8O

**Change approaches to co-produce energy and food simultaneously**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Integrating production systems within agrifood systems—such as silvopastoral, crop-livestock integration, and forestry—should be expanded to explore new innovations that enable the joint production of food and electricity. Agrivoltaic systems, for instance, offer potential co-benefits such as yield gains, particularly relevant in the context of climate change. Another promising example is the combination of offshore aquaculture and wind farms.

#### Required object

- approaches to co-produce energy and food simultaneously

#### Qualifying interventions

- agrivoltaic system
- offshore aquaculture co-located with wind farms
- food-and-electricity co-production
- energy generation integrated with silvopastoral or crop-livestock systems
- dual-use land or water production system

#### Required outcomes

- simultaneous food and energy output
- higher land or water productivity
- yield or resilience co-benefits
- reduced competition between energy and food land uses

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- solar farm displacing food production
- renewable energy adjacent to agriculture with no functional integration
- agroforestry with no energy co-production
- biofuel crop production that competes with food

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- farm
- pasture
- aquaculture area
- offshore zone
- integrated production landscape

#### Commonly confused with

- 1G
- 5L
- 8I

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 8P

**Improve the use and production of fertilizers**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

The role of organic fertilizers should be increased where relevant, while reducing the demand for traditional chemical fertilizers. In parallel, the energy requirements associated with the production of these fertilizers should also be lowered.

#### Required object

- the use and production of fertilizers

#### Qualifying interventions

- organic fertilizer expansion
- reduction of conventional chemical-fertilizer demand
- energy-efficient fertilizer manufacturing
- green-ammonia or low-carbon fertilizer production
- fertilizer-use and production reform
- recovery of nutrients into fertilizer

#### Required outcomes

- lower energy use and emissions from fertilizer production
- reduced demand for traditional chemical fertilizers
- greater use of organic or recycled nutrients
- maintained soil fertility and crop productivity

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- farm nutrient-management action with no fertilizer-production or energy component
- fertilizer subsidy increasing conventional use
- organic fertilizer promotion without relevance to chemical demand or energy
- general industrial efficiency outside fertilizer

#### Relevant actors or beneficiaries

- fertilizer factory

#### Scale

- fertilizer factory
- farm
- nutrient-recovery system
- national fertilizer policy

#### Commonly confused with

- 3D

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 8Q

**Improve international collaboration for clean bioenergy**

- **Scale requirement** · `mandatory`
- **Domain Other action** · `false`

#### Full description

Foster global cooperation to facilitate knowledge sharing, technology transfer and capacity-building, enabling both developed and developing nations to participate in the transition to clean bioenergy.

#### Required object

- international collaboration for clean bioenergy

#### Qualifying interventions

- international bioenergy knowledge-sharing platform
- technology transfer
- cross-country capacity building
- North-South or South-South bioenergy cooperation
- joint research or demonstration
- international financing or standards support for clean bioenergy

#### Required outcomes

- broader participation in clean bioenergy transition
- diffusion of technology and know-how
- capacity in developing countries
- coordinated global progress

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- domestic-only bioenergy programme
- general renewable-energy cooperation with no bioenergy focus
- commercial export promotion without knowledge or capacity transfer
- international meeting with no substantive cooperation mechanism

#### Relevant actors or beneficiaries

- research institution

#### Scale

- international
- regional
- developed and developing country
- research institution
- public or private sector

#### Commonly confused with

- 0C

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 8R

**Clean Energy - Other ongoing or planned activities not mentioned above which you deem relevant**

- **Scale requirement** · `contextual`
- **Domain Other action** · `true`

#### Full description

Other clean energy-related activities.

#### Required object

- substantive clean energy intervention not covered by a more specific Roadmap Action

#### Qualifying interventions

- substantive clean-energy intervention in agrifood systems not covered by actions 8A–8Q

#### Required outcomes

- lower emissions, improved energy access, efficiency, renewable-energy use, or sustainable bioenergy in agrifood systems

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- activity already classifiable under actions 8A–8Q
- general energy-sector action with no agrifood linkage
- fossil-energy expansion without a transition or emissions-reduction mechanism

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- clean energy domain

#### Commonly confused with

*No entries in the source.*

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `true` |
| `require_no_matching_specific_action_in_domain` | `true` |
| `specific_action_range_test_required` | `"8A–8Q"` |

## Inclusive Policies

[9A](#9a) · [9B](#9b) · [9C](#9c) · [9D](#9d) · [9E](#9e) · [9F](#9f) · [9G](#9g) · [9H](#9h) · [9I](#9i) · [9J](#9j) · [9K](#9k) · [9L](#9l) · [9M](#9m) · [9N](#9n) · [9O](#9o)

### 9A

**Protect the rule of law at the national and international levels and ensure equal access to justice for all**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Prevention of violent conflicts should be accelerated, and SDG 16 achieved. Additional efforts are needed in regions impacted by climate change, since it could be a vector of conflict through increase pressure on natural resources and forced displacement. Without peaceful conditions, investments in food security and nutrition and adaptation capacity will be hindered, and mitigation efforts compromised due to predatory or destructive behavior towards natural resources. Ensure that the rights of vulnerable groups, especially women and Indigenous Groups, have their rights protected, restored or improved – in particular, equal rights regarding access to ownership of assets like land. Protect women’s rights as well as those of Indigenous People following the United Nations Declaration on the Rights of Indigenous People. Strong and legitimate institutions, as part of SDG 16, should contribute to these rights.

#### Required object

- the rule of law at the national and international levels and ensure equal access to justice for all

#### Qualifying interventions

- rule-of-law strengthening
- equal access to justice
- conflict-prevention institution
- protection or restoration of women's and Indigenous rights
- equal land or asset ownership rights
- rights-based climate and food-security governance

#### Required outcomes

- peaceful conditions for food security and climate action
- protected vulnerable-group rights
- reduced resource-related conflict
- equal justice and asset access
- strong and legitimate institutions

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- general security operation with no rule-of-law or rights safeguard
- land programme without equal-rights provisions
- environmental protection enforced through dispossession
- justice reform unrelated to agrifood, climate, natural resources, or vulnerable groups

#### Relevant actors or beneficiaries

- women
- Indigenous People

#### Scale

- national justice system
- international rule-based system
- conflict-affected region
- women
- Indigenous People

#### Commonly confused with

- 5H
- 6L

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 9B

**Improve education in rural communities, especially for women and girls, to ensure inclusive and equitable quality education, and promote lifelong learning opportunities**

- **Scale requirement** · `mandatory`
- **Domain Other action** · `false`

#### Full description

As part of the efforts to achieve SDG 5 on education, the efforts to target rural communities should be accelerated since they fall short of expected levels. Adopting new technologies for adapting to climate change, implementing and understanding mitigation schemes, or benefiting from nutrition information requires an increasing amount of human capital. Providing primary- and secondary-level education to actors in agrifood systems is a necessary condition for ensuring that no one is left behind.

#### Required object

- education in rural communities, especially for women and girls, to ensure inclusive and equitable quality education, and promote lifelong learning opportunities

#### Qualifying interventions

- primary education in rural communities
- secondary education in rural communities
- girls' education programme
- lifelong learning for agrifood actors
- rural digital and climate literacy
- inclusive education enabling technology and nutrition uptake

#### Required outcomes

- inclusive and equitable quality education
- greater human capital for agrifood transformation
- women and girls not left behind
- capacity to use climate, mitigation, and nutrition information

#### Mandatory qualifiers

- rural communities
- inclusive quality education
- women and girls where relevant

#### Disqualifiers

- short technical training only
- urban education programme with no rural inclusion
- agricultural extension for adult farmers only
- school feeding with no education-access or learning component

#### Relevant actors or beneficiaries

- rural community
- girl
- agrifood-system actor
- primary or secondary school

#### Scale

- rural community
- woman
- girl
- agrifood-system actor
- primary or secondary school

#### Commonly confused with

- 3K

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 9C

**Improve the capacity of students, especially for women and girls, in LIMCs to achieve higher education in the fields of biology, agronomy, crop science, veterinary science, nutrition and soil sciences**

- **Scale requirement** · `mandatory`
- **Domain Other action** · `false`

#### Full description

Addressing future challenges in food security, nutrition, and climate resilience will require context-specific solutions - particularly in low- and middle-income countries facing high demographic growth, heightened vulnerability, and urgent development needs. Expanding access to higher education in fields relevant to the transformation of agrifood systems is essential, especially for women and girls. These fields notably include biology, agronomy, crop science, veterinary science, nutrition, and soil sciences. Domestic and international programs should support the development of training curricula and institutions that respond to both current and anticipated needs, ensuring a pipeline of Master’s and PhD-level graduates equipped to lead this transformation.

#### Required object

- the capacity of students, especially for women and girls, in LIMCs to achieve higher education in the fields of biology, agronomy, crop science, veterinary science, nutrition and soil sciences

#### Qualifying interventions

- higher-education access for women and girls
- scholarship in agrifood sciences
- Master's or PhD training
- development of biology, agronomy, crop, veterinary, nutrition, or soil-science curricula
- institutional capacity for advanced agrifood education
- international academic partnership

#### Required outcomes

- pipeline of advanced specialists
- context-specific agrifood solutions
- greater participation of women and girls in science
- research and leadership capacity in LMICs

#### Mandatory qualifiers

- higher education in listed agrifood or biological sciences
- students in LMICs
- women and girls where relevant

#### Disqualifiers

- primary or secondary education
- short farmer training
- higher education unrelated to specified agrifood fields
- scholarship programme with no LMIC or women-and-girls inclusion dimension

#### Relevant actors or beneficiaries

- woman or girl student
- research institution

#### Scale

- LMIC university
- woman or girl student
- graduate programme
- research institution

#### Commonly confused with

*No entries in the source.*

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 9D

**Improve social protection systems**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Strengthened social protection systems enhance the capacity to swiftly reach and assist vulnerable populations, ensure timely support, facilitate effective adaptation and recovery efforts, and ensure seamless delivery of multiple services. This requires developing essential operational systems including national ID, national registry and payment/delivery systems. One such example is interoperable social and farmer registries that facilitate targeting and efficient distribution of benefits.

#### Required object

- social protection systems

#### Qualifying interventions

- national social protection system
- national ID for benefit delivery
- social or farmer registry
- interoperable registry
- cash or in-kind payment and delivery system
- shock-responsive social protection
- integrated multi-service delivery

#### Required outcomes

- rapid and effective support to vulnerable populations
- timely adaptation and recovery assistance
- efficient targeting and benefit delivery
- seamless provision of multiple services

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- one-off emergency cash transfer with no system strengthening
- agricultural beneficiary list used for one project only
- general digital ID with no social-protection function
- social programme expansion without operational delivery systems

#### Relevant actors or beneficiaries

- household
- vulnerable population
- farmer registry

#### Scale

- national system
- household
- vulnerable population
- social registry
- farmer registry

#### Commonly confused with

- 9E
- 9H

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 9E

**Protect vulnerable groups, especially women, impacted by climate change through well-designed social safety net programs**

- **Scale requirement** · `mandatory`
- **Domain Other action** · `false`

#### Full description

Social safety net and public employment programs should explicitly incorporate climate vulnerability into their targeting criteria. They should also address the root causes of vulnerability to climate shocks and strengthen resilience through investments in human capital, adaptation efforts, and related activities. These programs should enable both anticipatory actions and ex-post responses. It is essential that women’s needs, challenges, and priorities are systematically integrated and adequately budgeted for in agrifood system and climate-related policies.

#### Required object

- vulnerable groups, especially women, impacted by climate change through well-designed social safety net programs

#### Qualifying interventions

- climate-responsive social safety net
- public employment programme with climate targeting
- anticipatory cash or in-kind support
- post-shock safety-net response
- resilience and human-capital investment
- gender-responsive climate budgeting
- targeting based on climate vulnerability

#### Required outcomes

- protected vulnerable groups from climate shocks
- stronger adaptation and recovery capacity
- addressed root causes of vulnerability
- women's needs integrated and funded

#### Mandatory qualifiers

- vulnerable groups affected by climate change
- social safety-net protection

#### Disqualifiers

- general poverty targeting with no climate-vulnerability criterion
- disaster relief with no safety-net or resilience mechanism
- climate project naming women but lacking budget or design provisions
- mitigation subsidy for producers only

#### Relevant actors or beneficiaries

- climate-vulnerable household
- agrifood-dependent community

#### Scale

- woman
- climate-vulnerable household
- public works participant
- agrifood-dependent community

#### Commonly confused with

- 9D
- 9F

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 9F

**Protect low-income and vulnerable groups from the side effects of mitigation or nutrition policies**

- **Scale requirement** · `mandatory`
- **Domain Other action** · `false`

#### Full description

Agrifood mitigation and nutrition policies may have unintended economic consequences for low-income and vulnerable groups, particularly when they lead to reduced production of certain commodities or shifts in prices and market incentives. These impacts should be addressed through well-designed compensation mechanisms. Adequate cash transfers and job training programs can help offset income losses and support transitions to alternative economic activities aligned with the evolving agrifood context.

#### Required object

- low-income and vulnerable groups from the side effects of mitigation or nutrition policies

#### Qualifying interventions

- compensation for adverse mitigation-policy impacts
- compensation for nutrition-policy impacts
- cash transfer for transition losses
- job training for alternative livelihoods
- distributional-impact mitigation
- just-transition measure for vulnerable agrifood groups

#### Required outcomes

- protected real income and food access
- offset losses from price or production shifts
- transition to alternative economic activities
- reduced regressive policy effects

#### Mandatory qualifiers

- low-income or vulnerable groups
- protection from adverse effects of mitigation or nutrition policies

#### Disqualifiers

- general social protection unrelated to a mitigation or nutrition policy side effect
- compensation to firms only
- policy impact assessment with no mitigation measure
- cash transfer with no identified adverse policy impact

#### Relevant actors or beneficiaries

- low-income household
- vulnerable worker
- farmer
- consumer
- policy-affected community

#### Scale

- low-income household
- vulnerable worker
- farmer
- consumer
- policy-affected community

#### Commonly confused with

- 9D
- 9E

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 9G

**Change the climate finance orientation to favor redirection towards social protection**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Directing more financing from climate finance initiatives towards national social protection systems can strengthen their contribution to more inclusive climate action. This requires integrating social protection into national climate strategies (e.g. NDCs) and investment programs. It also involves facilitating the participation of ministries of social development in the design and implementation of these interventions. In parallel, targeted advocacy is needed to encourage climate finance initiatives - such as the Loss and Damage Fund, Global Shield, Green Climate Fund, Global Environment Facility, and Adaptation Fund - to more purposefully allocate resources to social protection instruments and systems.

#### Required object

- the climate finance orientation to favor redirection towards social protection

#### Qualifying interventions

- allocation of climate finance to social protection
- integration of social protection into NDCs
- social-development ministry participation in climate investment
- advocacy to climate funds
- Loss and Damage, GCF, GEF, Adaptation Fund, or Global Shield financing for social protection
- climate-finance instrument supporting national delivery systems

#### Required outcomes

- more inclusive climate action
- stronger national social protection systems
- purposeful climate-finance allocation to vulnerable groups
- institutional integration of climate and social policy

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- social-protection budget with no climate-finance source
- climate project with small social co-benefit but no system orientation
- general climate-finance mobilization
- advocacy with no target fund or social-protection instrument

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- national climate strategy
- climate fund
- social protection ministry
- international finance initiative

#### Commonly confused with

- 9D
- 9J

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 9H

**Improve social safety net programs to consider nutritional needs, especially for women, and promote healthy diets**

- **Scale requirement** · `mandatory`
- **Domain Other action** · `false`

#### Full description

In addition to income criteria, the specific nutritional needs of targeted populations should be considered to ensure that vulnerable groups are adequately supported by one scheme or another—such as cash transfers or food subsidies. Support should be notably provided to women since evidence shows that directing support to women is more likely to yield benefits for household diets and child health. In addition, food subsidies, whether in cash or in kind, should be structured to encourage the consumption of healthy diets.

#### Required object

- social safety net programs to consider nutritional needs, especially for women, and promote healthy diets

#### Qualifying interventions

- nutrition-sensitive cash transfer
- healthy-food subsidy
- food transfer designed for dietary quality
- nutritional-needs targeting
- women-directed benefit
- social safety net linked to healthy diets

#### Required outcomes

- adequate support for nutritional needs
- healthier household diets
- improved child health
- greater diet affordability and quality
- gender-responsive benefit delivery

#### Mandatory qualifiers

- social safety-net programmes
- nutritional needs and healthy diets
- women where relevant

#### Disqualifiers

- income-targeted transfer with no nutrition design
- general food subsidy focused only on calories or staple volume
- nutrition education without a safety-net instrument
- school meal programme better classified under 4G

#### Relevant actors or beneficiaries

- vulnerable household

#### Scale

- woman
- child
- vulnerable household
- cash-transfer programme
- food-subsidy programme

#### Commonly confused with

- 4G
- 9D

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 9I

**Change agricultural, food and beverage policies to align with prioritization of healthy diets and climate actions**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Many current agricultural and farm policies still incentivize practices that are harmful to the environment or to people. Efforts to reform and 'repurpose' those policies should redirect financial resources toward research and development, extension services, cash transfers to vulnerable farmers, payments for ecosystem services, and risk management instruments. Support may also be redirected from producers to consumers. As these policies often span sub-sectors and policy domains, rebalancing the full portfolio will require a transversal and coordinated approach.

#### Required object

- agricultural, food and beverage policies to align with prioritization of healthy diets and climate actions

#### Qualifying interventions

- repurposing agricultural, food, or beverage policy
- reallocation from harmful incentives
- support for R&D or extension aligned with climate and diets
- cash transfer to vulnerable farmers
- payment for ecosystem services
- risk-management instrument
- shift of support from producers to consumers
- coordinated portfolio reform

#### Required outcomes

- healthy diets and climate action prioritized together
- reduced environmentally or socially harmful incentives
- coherent cross-sector policy portfolio
- support for vulnerable producers and consumers

#### Mandatory qualifiers

- agricultural, food, or beverage policy reform
- explicit healthy-diet prioritization and/or climate-action alignment

#### Disqualifiers

- single programme adjustment with no broader policy realignment
- climate-only subsidy reform with no diet consideration
- nutrition-only consumer campaign
- agricultural support expansion without repurposing harmful incentives

#### Relevant actors or beneficiaries

- producer and consumer support system

#### Scale

- farm policy
- food and beverage policy
- subsector portfolio
- producer and consumer support system

#### Commonly confused with

- 3M
- 4I
- 6M

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 9J

**Improve the financial system to reinforce risk management strategies and enhance uptake of investments**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Create risk-sharing mechanisms to support local lending and micro-credit institutions in extending lending periods, while ensuring compatibility with the broader objectives of the lending institutions. Promote climate-smart investments through the development of specific financial products that are recognized by the market. Develop a macro-level catastrophic insurance scheme through a global risk pooling mechanism to support countries in addressing  risks related to climate, food security, and nutrition. Improve women’s access to financial services, including weather index-based insurance.

#### Required object

- the financial system to reinforce risk management strategies and enhance uptake of investments

#### Qualifying interventions

- risk-sharing mechanism for local lenders
- longer-tenor agricultural or climate lending
- market-recognized climate-smart financial product
- catastrophic insurance or global risk pool
- microcredit for agrifood investment
- weather-index insurance
- women's financial inclusion

#### Required outcomes

- greater uptake of climate-smart investments
- improved access to finance
- better management of climate, food-security, and nutrition risks
- longer investment horizons
- women's access to financial services

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- general credit expansion with no risk-management or climate-smart criterion
- grant programme with no financial-system mechanism
- crop insurance without broader access or risk design
- financial literacy campaign only

#### Relevant actors or beneficiaries

- microfinance institution
- farmer

#### Scale

- local bank
- microfinance institution
- farmer
- woman
- country
- global risk pool

#### Commonly confused with

- 2H
- 5E

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 9K

**Protect an open and rule-based global trading system and avoid unpredictable or untransparent trade policy measures**

- **Scale requirement** · `mandatory`
- **Domain Other action** · `false`

#### Full description

Trade contributes towards improving food security and nutrition. In the short term, trade provides a mechanism for addressing production shortfalls due to extreme weather events. In the long term, it contributes towards adjusting agricultural production in an efficient manner across countries and accelerates the adoption of innovations.

#### Required object

- an open and rule-based global trading system and avoid unpredictable or untransparent trade policy measures

#### Qualifying interventions

- protection of open and rule-based trade
- transparent trade-policy rule
- disciplines on unpredictable export or import restrictions
- trade facilitation for food security
- international trade cooperation during shocks

#### Required outcomes

- reliable access to food during production shortfalls
- predictable markets
- efficient long-term production adjustment
- faster diffusion of innovation
- reduced food-security harm from arbitrary trade measures

#### Mandatory qualifiers

- open and rules-based global trade system
- avoidance of unpredictable or non-transparent trade measures

#### Disqualifiers

- protectionist measure justified only by domestic industry support
- trade restriction with no transparency or predictability safeguard
- local market-access project
- environmental certification rule better classified under 9L

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- international trade
- agricultural commodity
- national trade policy
- global trading system

#### Commonly confused with

- 0C
- 9L

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 9L

**Improve trade rules and global consultative processes to develop shared methods and recognitions for common environmental labels and certifications**

- **Scale requirement** · `mandatory`
- **Domain Other action** · `false`

#### Full description

Trade can play a key role in supporting mitigation efforts and reducing global agricultural GHG emissions - particularly when GHG externalities are included in pricing mechanisms, regulated through certification schemes, or communicated to consumers via labelling. To avoid market fragmentation and potential trade disputes, it is essential to reach consensus on how to define and calculate carbon footprints and to establish measures that facilitate trade in low-carbon footprint products.

#### Required object

- trade rules and global consultative processes to develop shared methods and recognitions for common environmental labels and certifications

#### Qualifying interventions

- international agreement on environmental labels
- mutual recognition of certifications
- shared carbon-footprint calculation method
- low-carbon product trade facilitation
- trade rule incorporating GHG externalities
- consultative process to prevent label-driven fragmentation

#### Required outcomes

- comparable and credible environmental claims
- reduced agricultural GHG emissions through trade incentives
- avoided market fragmentation and trade disputes
- easier trade in low-carbon products

#### Mandatory qualifiers

- trade rules or global consultation
- shared methods or mutual recognition for environmental labels/certifications

#### Disqualifiers

- domestic label with no mutual recognition
- nutrition labelling only
- trade agreement with no environmental method or certification
- carbon border measure imposed without shared methodology or consultation

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- international
- regional trade bloc
- product certification
- agricultural value chain

#### Commonly confused with

- 0C
- 4C
- 9K

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 9M

**Improve knowledge exchange and learning on inclusive policies and policy reform agendas**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Emerging experiences should be identified and shared through dedicated learning platforms, networks, and South–South cooperation initiatives. These mechanisms can support both state and non-state actors - notably governments, development agencies, civil society organizations, multilateral development banks, bilateral agencies, and climate finance initiatives - in exchanging knowledge and aligning efforts across food security, nutrition, agriculture, climate, and social protection agendas.

#### Required object

- knowledge exchange and learning on inclusive policies and policy reform agendas

#### Qualifying interventions

- inclusive-policy learning platform
- policy reform network
- South-South cooperation
- cross-institution knowledge exchange
- documentation and dissemination of emerging experience
- coordination across food, nutrition, agriculture, climate, and social protection

#### Required outcomes

- shared learning
- aligned policy-reform efforts
- diffusion of effective inclusive-policy experience
- greater coherence among state and non-state actors

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- one-off conference with no sustained learning mechanism
- technical training limited to one project
- knowledge platform unrelated to inclusive policies
- coordination forum with no exchange of evidence or reform experience

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- government
- development agency
- civil society
- MDB
- bilateral agency
- climate-finance initiative

#### Commonly confused with

- 9N

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 9N

**Improve science and policy interface**

- **Scale requirement** · `contextual`
- **Domain Other action** · `false`

#### Full description

Support structured dialogue among scientists, policymakers, and other relevant stakeholders to promote inclusive science and evidence-based policymaking. This will enhance coherence, foster shared ownership, and enable collective action. Provide guidance on the importance of a regulatory environment that not only addresses risk management but also encourages innovation and the adoption of new technologies. Regulatory adjustments will be introduced to keep pace with the accelerating speed of innovation and evolving challenges, including those driven by climate change.

#### Required object

- science and policy interface

#### Qualifying interventions

- structured scientist–policymaker dialogue
- science-policy interface
- evidence-to-policy mechanism
- inclusive stakeholder deliberation
- regulatory sandbox or adaptive regulation for innovation
- guidance balancing risk management and technology adoption
- periodic regulatory update

#### Required outcomes

- evidence-based policymaking
- policy coherence and shared ownership
- collective action
- responsible adoption of innovation
- regulation that keeps pace with climate and technological change

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- research publication with no policy-interface mechanism
- stakeholder consultation without scientific evidence
- deregulation with no risk management
- technology deployment with no regulatory or policy dialogue

#### Relevant actors or beneficiaries

- research institution

#### Scale

- scientist
- policymaker
- regulator
- stakeholder
- research institution
- national policy system

#### Commonly confused with

- 9M

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `false` |

### 9O

**Inclusive policies - Other ongoing or planned activities not mentioned above which you deem relevant**

- **Scale requirement** · `contextual`
- **Domain Other action** · `true`

#### Full description

Other inclusive policies-related activities.

#### Required object

- substantive inclusive policies intervention not covered by a more specific Roadmap Action

#### Qualifying interventions

- substantive inclusive-policy intervention not covered by actions 9A–9N

#### Required outcomes

- greater inclusion, rights, social protection, equitable finance, policy coherence, or participation in agrifood transformation

#### Mandatory qualifiers

*No entries in the source.*

#### Disqualifiers

- activity already classifiable under actions 9A–9N
- generic policy reform with no inclusion mechanism
- sectoral technical intervention with no rights, distributional, social-protection, finance, or participation dimension

#### Relevant actors or beneficiaries

*No entries in the source.*

#### Scale

- inclusive policies domain

#### Commonly confused with

*No entries in the source.*

#### Additional matching logic

| Setting | Value |
| --- | --- |
| `domain_other_action` | `true` |
| `require_no_matching_specific_action_in_domain` | `true` |
| `specific_action_range_test_required` | `"9A–9N"` |
