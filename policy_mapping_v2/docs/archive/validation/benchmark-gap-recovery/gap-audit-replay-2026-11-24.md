# Livestock Bill gap audit replay

Run `2026-11-24_08-08-27_gpt-6-luna`. Reused the original PDF, saved screening, evidence, matching and closure. Verified the 129 Roadmap criteria and saved inputs by hash. New API requests **0**.

- All 8 checked candidates receive the expected canonical comparison codes. Comparison does not select a code.
- Linked the statutory training-centre and feed-licensing provisions. Page ownership and the distinction between quote proof and comparison context were preserved.
- The vaccine reserve, genetics lab and feed licence enter the focused queue. The replay selected **12** within the 12-review limit.
- Stage 3 and Stage 7 both surface the expected seat clauses on actual PDF pages **18, 37, 41 and 45**. No seat cues were generated on pages 1–10.
- Repaired the clause references on pp. 25, 39 and 66 and the database quote on p. 42. Restored the p. 61–62 evidence and separated independently assessable duties on pp. 19 and 59.

The recorded audit package includes the tested routes, source repair events and resulting locators. It verifies preparation and recovery selection. No model judgments, final rows, accuracy percentages or repeatability rates were recomputed.

## Workflow data

```yaml
focused_reviews:
  D001-A00026:
  - MATCHER_INCLUDED_VALIDATOR_EXCLUDED
  D001-A00050:
  - MATCHER_INCLUDED_VALIDATOR_EXCLUDED
  - PROVISIONAL_INSTRUMENT_REPAIR
  D001-A00060:
  - MATCHER_INCLUDED_VALIDATOR_EXCLUDED
  D001-A00088:
  - MATCHER_INCLUDED_VALIDATOR_EXCLUDED
  D001-A00119:
  - PROVISIONAL_INSTRUMENT_REPAIR
  - GOVERNED_MECHANISM_REVIEW
  D001-A00143:
  - PROVISIONAL_INSTRUMENT_REPAIR
  - GOVERNED_MECHANISM_REVIEW
  D001-A00144:
  - MATCHER_INCLUDED_VALIDATOR_EXCLUDED
  - GOVERNED_MECHANISM_REVIEW
  D001-A00145:
  - GOVERNED_MECHANISM_REVIEW
  D001-A00146:
  - PROVISIONAL_INSTRUMENT_REPAIR
  - GOVERNED_MECHANISM_REVIEW
  D001-A00147:
  - PROVISIONAL_INSTRUMENT_REPAIR
  - GOVERNED_MECHANISM_REVIEW
  D001-A00151:
  - MATCHER_INCLUDED_VALIDATOR_EXCLUDED
  D001-A00185:
  - GOVERNED_MECHANISM_REVIEW
linked_provisions:
  D001-A00174: 82(1)
  D001-A00175: 82(2)
  D001-A00186: 93(3)
locator_results:
  D001-A00075: PDF p. 25; §18(2)
  D001-A00119: PDF p. 39; §41(e)
  D001-A00132: PDF p. 42; §46(g)
  D001-A00207: PDF p. 66; §99(2)(o)
paid_requests: 0
routes:
  D001-A00022:
  - 6O
  D001-A00127:
  - 1C
  - 1J
  D001-A00143:
  - 1A
  D001-A00185:
  - 1J
  D001-A00207:
  - 1J
  - 9O
  D001-A00322:
  - 9N
  D001-A00325:
  - 9N
  D001-A00378:
  - 9O
seat_pages:
  Stage 3:
  - 18
  - 37
  - 41
  - 45
  Stage 7:
  - 18
  - 37
  - 41
  - 45
source_events:
- candidate_ids:
  - D001-A00183
  event_type: LEGISLATIVE_REJECTED_ACTION_RESTORED
  page_ids:
  - D001-P00061
  - D001-P00062
  payload:
    draft:
      atomic_measure: Regulatory framework for the enumerated breeding matters
      audit_notes: The provision authorizes regulations; it does not itself establish each listed substantive mechanism. The
        listed topics are kept together as one regulation-making power.
      candidate_status: Pending
      document_context_page_ids: []
      domain: Livestock
      evidence_quote: (1) The Cabinet Secretary may, in consultation with the Authority, make regulations for the better carrying
        out of the provisions relating to breeding. Despite the generality of subsection (1), the Cabinet Secretary may make
        regulations prescribing- (a) pedigree, performance testing and estimation of breeding Value; (b) mechanisms for improved
        breeding; (c) the identification and multiplication of breeding material; (d) genetic evaluation; (e) the maintenance
        of herd-books, studbooks, flockbooks and animal breeding registers; (f) the issuing of pedigree certificates; (g)
        registration of breeding organisations, licensing of breeders and their breeding stock; (h) procedure for import and
        export of animal genetic material; (i) procedure for coordination with other agencies in respect to genetic materials;
        (j) Certificates of parentage; and (k) marketing of animal genetic material.
      extraction_explanation: Proposal only. Adoption or commencement is unverified. The Bill authorizes the Cabinet Secretary,
        in consultation with the Authority, to make regulations for breeding, including the expressly listed subjects.
      instrument_type: Regulation
      numeric_target_present: false
      page_or_section: PDF pp. 61–62, breeding-regulations provision
      policy_action: Authorize regulations for carrying out the Bill's breeding provisions, including the specifically listed
        breeding and genetic-material matters.
      policy_document: The Livestock Bill, 2024
      publisher: ''
      semantic_relation: null
      source_language: ''
      source_term: ''
      source_unit_ids:
      - D001-P00061
      - D001-P00062
      terminology_check_required: false
      terminology_note: ''
      terminology_reference: ''
      year: '2024'
    source_pdf_sha256: e98ca7c423ad4fb603657b9437ffa08eed95b864668fa2c9de8dea867cd17515
    verified_quote: "(1) The Cabinet Secretary may, in consultation\nwith the Authority, make regulations for the better carrying\nout
      of the provisions relating to breeding.\n\n(2) Despite the generality\n of\n subsection (1), the\nCabinet Secretary
      may make regulations prescribing—\n\n(a) pedigree, performance testing and estimation of\n\nbreeding Value;\n(b) mechanisms
      for improved breeding;\n(c) the identification and multiplication of breeding\n\nmaterial ;’\n\n(d) geneti c evaluation;\n\n(e)
      the maintenance of herd-books, studbooks, flock-\n\nbooks and animal breeding registers;\n\n(f) the issuing of pedigree
      certificates;\n\n(g) registration of breeding organisations, licensing of\n\nbreeders and their breeding stock;\n(h)
      procedure for import and export of animal genetic\n\nmaterial ;\n\n(i) procedure for coordination with other agencies
      i n\n\nrespect to genetic materials;\n\n(j) Certificates of parentage; and\n(k) marketing of animal genetic material."
  pipeline_stage: mapping
  source_id: D001
  status: VERIFIED
  summary: Restored a cross-page action blocked by the earlier quote check.
- candidate_ids:
  - D001-A00132
  event_type: LEGISLATIVE_SOURCE_QUOTE_REPAIRED
  page_ids:
  - D001-P00042
  payload:
    after: "(g) establish\n and\n maintain\n appropriate tsetse and\ntrypanosomiasis\n knowledge,\n information\n and\ncommunication
      system and data base based on\ncontemporary science and technology;"
    before: (g) establish and maintain appropriate tsetse and trypanosomiasis knowledge, information and communication system
      and data báse based on contemporary science and technology;
    source_pdf_sha256: e98ca7c423ad4fb603657b9437ffa08eed95b864668fa2c9de8dea867cd17515
  pipeline_stage: workflow_evidence
  source_id: D001
  status: VERIFIED
  summary: Confirmed the replacement quote in the original PDF bodies.
- candidate_ids:
  - D001-A00140
  event_type: LEGISLATIVE_SOURCE_QUOTE_REPAIRED
  page_ids:
  - D001-P00045
  payload:
    after: "in collaboration with county governments and\n\nother\n institutions,\n undertake\n conservation\n of\nanimal
      genetic resources;"
    before: 'in collaboration with county governments and


      other institutions, undertake conservation of


      animal génetic resources;'
    source_pdf_sha256: e98ca7c423ad4fb603657b9437ffa08eed95b864668fa2c9de8dea867cd17515
  pipeline_stage: workflow_evidence
  source_id: D001
  status: VERIFIED
  summary: Confirmed the replacement quote in the original PDF bodies.
- candidate_ids:
  - D001-A00048
  - D001-A00298
  - D001-A00299
  event_type: LEGISLATIVE_COMPOSITE_SPLIT
  page_ids:
  - D001-P00019
  payload:
    children:
    - D001-A00298
    - D001-A00299
    parent:
      atomic_measure: Breeding-animal identification, registration, recording and evaluation procedures
      audit_notes: Paired operational functions retained together as provided in the clause.
      candidate_id: D001-A00048
      candidate_status: Pending
      document_context_page_ids: []
      domain: Livestock
      evidence_quote: approve stud identification, register breeding animals and undertake performance recording and genetic
        evaluation;
      extraction_explanation: Proposal only. Adoption or commencement is unverified. The clause establishes a combined procedure
        covering stud identification, breeding-animal registration and performance/genetic evaluation.
      instrument_type: Regulation
      numeric_target_present: false
      origin_chunk_id: D001-C0005
      page_or_section: PDF p. 19
      policy_action: Approve stud identification, register breeding animals, and undertake performance recording and genetic
        evaluation.
      policy_document: The Livestock Bill, 2024
      publisher: ''
      semantic_relation: null
      source_id: D001
      source_language: ''
      source_term: ''
      source_unit_ids:
      - D001-P00019
      terminology_check_required: false
      terminology_note: ''
      terminology_reference: ''
      year: '2024'
    source_method: local source-image OCR
  pipeline_stage: mapping
  source_id: D001
  status: VERIFIED
  summary: Split the source-backed obligations before matching.
- candidate_ids:
  - D001-A00176
  - D001-A00300
  - D001-A00301
  event_type: LEGISLATIVE_COMPOSITE_SPLIT
  page_ids:
  - D001-P00059
  payload:
    children:
    - D001-A00300
    - D001-A00301
    parent:
      atomic_measure: Commercial livestock breeding conditional on registration and a valid license; prescribed breeder returns
        on animal identity, pedigree and performance.
      audit_notes: The registration, licensing and returns are related requirements in the same breeder-control provision;
        evidence is contiguous.
      candidate_id: D001-A00176
      candidate_status: Pending
      document_context_page_ids: []
      domain: Livestock
      evidence_quote: 83. (1) A person shall not engage in commercial livestock breeding unless that person (a) is registered
        under this Act; and (b) holds a valid license issued to operate as such. (2) An application for registration or licensing
        under this section shall be made in the manner prescribed in regulations. (3) A livestock breeder shall file such
        returns on animal identity, pedigree and performance as may be prescribed in regulations.
      extraction_explanation: Action wording corrected against the original PDF provision.
      instrument_type: Regulation
      numeric_target_present: false
      origin_chunk_id: D001-C0012
      page_or_section: PDF p. 59
      policy_action: Make engagement in commercial livestock breeding conditional on the person being registered under the
        Act and holding a valid license issued to operate as such; require livestock breeders to file returns on animal identity,
        pedigree and performance as prescribed in regulations.
      policy_document: The Livestock Bill, 2024
      publisher: ''
      semantic_relation: null
      source_id: D001
      source_language: ''
      source_term: ''
      source_unit_ids:
      - D001-P00059
      terminology_check_required: false
      terminology_note: ''
      terminology_reference: ''
      year: '2024'
    source_method: source image
  pipeline_stage: mapping
  source_id: D001
  status: VERIFIED
  summary: Split the source-backed obligations before matching.
- candidate_ids:
  - D001-A00183
  - D001-A00302
  - D001-A00303
  - D001-A00304
  - D001-A00305
  - D001-A00306
  - D001-A00307
  - D001-A00308
  - D001-A00309
  event_type: LEGISLATIVE_COMPOSITE_SPLIT
  page_ids:
  - D001-P00061
  - D001-P00062
  payload:
    children:
    - D001-A00302
    - D001-A00303
    - D001-A00304
    - D001-A00305
    - D001-A00306
    - D001-A00307
    - D001-A00308
    - D001-A00309
    parent:
      atomic_measure: Regulatory framework for the enumerated breeding matters
      audit_notes: The provision authorizes regulations; it does not itself establish each listed substantive mechanism. The
        listed topics are kept together as one regulation-making power.
      candidate_id: D001-A00183
      candidate_status: Pending
      document_context_page_ids: []
      domain: Livestock
      evidence_quote: "(1) The Cabinet Secretary may, in consultation\nwith the Authority, make regulations for the better
        carrying\nout of the provisions relating to breeding.\n\n(2) Despite the generality\n of\n subsection (1), the\nCabinet
        Secretary may make regulations prescribing—\n\n(a) pedigree, performance testing and estimation of\n\nbreeding Value;\n(b)
        mechanisms for improved breeding;\n(c) the identification and multiplication of breeding\n\nmaterial ;’\n\n(d) geneti
        c evaluation;\n\n(e) the maintenance of herd-books, studbooks, flock-\n\nbooks and animal breeding registers;\n\n(f)
        the issuing of pedigree certificates;\n\n(g) registration of breeding organisations, licensing of\n\nbreeders and
        their breeding stock;\n(h) procedure for import and export of animal genetic\n\nmaterial ;\n\n(i) procedure for coordination
        with other agencies i n\n\nrespect to genetic materials;\n\n(j) Certificates of parentage; and\n(k) marketing of animal
        genetic material."
      extraction_explanation: Proposal only. Adoption or commencement is unverified. The Bill authorizes the Cabinet Secretary,
        in consultation with the Authority, to make regulations for breeding, including the expressly listed subjects.
      instrument_type: Regulation
      numeric_target_present: false
      origin_chunk_id: D001-C0012
      page_or_section: PDF p. 61; PDF p. 62
      policy_action: Authorize regulations for carrying out the Bill's breeding provisions, including the specifically listed
        breeding and genetic-material matters.
      policy_document: The Livestock Bill, 2024
      publisher: ''
      semantic_relation: null
      source_id: D001
      source_language: ''
      source_term: ''
      source_unit_ids:
      - D001-P00061
      - D001-P00062
      terminology_check_required: false
      terminology_note: ''
      terminology_reference: ''
      year: '2024'
    source_method: native PDF
  pipeline_stage: mapping
  source_id: D001
  status: VERIFIED
  summary: Split the source-backed obligations before matching.
- candidate_ids:
  - D001-A00144
  event_type: LEGISLATIVE_OPERATIVE_VERBS_RESTORED
  page_ids:
  - D001-P00046
  payload:
    after: Research on, develop, adopt and promote reproductive technologies for animal reproduction in collaboration with
      other institutions.
    before: Research on and develop reproductive technologies for animal reproduction in collaboration with other institutions.
    source_quote: in collaboration with other institutions, research on, develop, adopt and promote reproductive technologies
      for animal reproduction;
  pipeline_stage: mapping
  source_id: D001
  status: VERIFIED
  summary: Restored the omitted implementation verbs from the exact source quote.
- candidate_ids:
  - D001-A00075
  event_type: LEGISLATIVE_LOCATOR_OCR_VERIFIED
  page_ids:
  - D001-P00024
  - D001-P00025
  payload:
    after:
      evidence_quote: 'In appointing members of the board under this

        section, the appointing authority shall observe the

        principles of gender and regional balance and have due

        regard to the principle of equal opportunities for persons

        with disabilities.'
      page_or_section: PDF p. 25; §18(2)
    before:
      evidence_quote: In appointing members of the board under this section, the appointing authority shall observe the principles
        of gender and regional balance and have due rep rd to the principle of equal opportunities for persons w i th di sabi
        l i t ies.
      page_or_section: PDF p. 25; §15(2)
    locator_verification:
      candidate_sha256: a4eb512aae79a557802df1e2cf03ae57af48c20017872564a0ca6d569f9416ca
      clause: 18(2)
      evidence_page_ids:
      - D001-P00025
      governing_page_id: D001-P00024
      method: source_image_rapidocr
      printed_section_marker: 18. (1) The management of the Organisation shall vest Boardofthe
      source_pdf_sha256: e98ca7c423ad4fb603657b9437ffa08eed95b864668fa2c9de8dea867cd17515
      status: verified
  pipeline_stage: mapping
  source_id: D001
  status: VERIFIED
  summary: Resolved a conflicting clause by reading the original page and heading.
- candidate_ids:
  - D001-A00115
  event_type: LEGISLATIVE_LOCATOR_OCR_VERIFIED
  page_ids:
  - D001-P00038
  payload:
    after:
      evidence_quote: 'produce safe, efficacious and affordable veterinary

        vaccines;'
      page_or_section: PDF p. 38; printed p. 799; §41(a)
    before:
      evidence_quote: produce safe, efficacious and affordable veterinary v acci nes;
      page_or_section: PDF p. 38; printed p. 799; §40(4)
    locator_verification:
      candidate_sha256: 8838a95446d5a0846916bd301090008c44a5fb6f6a531c513a2b1389d6153dbd
      clause: 41(a)
      evidence_page_ids:
      - D001-P00038
      governing_page_id: D001-P00038
      method: source_image_rapidocr
      printed_section_marker: 41. The functions of the Institute shall be to—
      source_pdf_sha256: e98ca7c423ad4fb603657b9437ffa08eed95b864668fa2c9de8dea867cd17515
      status: verified
  pipeline_stage: mapping
  source_id: D001
  status: VERIFIED
  summary: Resolved a conflicting clause by reading the original page and heading.
- candidate_ids:
  - D001-A00116
  event_type: LEGISLATIVE_LOCATOR_OCR_VERIFIED
  page_ids:
  - D001-P00038
  payload:
    after:
      evidence_quote: 'manufacture, market and distribute veterinary

        vaccines, locally, regionally and internationally;'
      page_or_section: PDF p. 38; printed p. 799; §41(b)
    before:
      evidence_quote: manufacture, market and distribute veterinary vaccines, locally, regionally and internationally;
      page_or_section: PDF p. 38; printed p. 799; §40(4)(b)
    locator_verification:
      candidate_sha256: 6ceced91f74fbc341e8538ab6db43b0712f0c7f7ef2e67e9015a39df2ac0b5ef
      clause: 41(b)
      evidence_page_ids:
      - D001-P00038
      governing_page_id: D001-P00038
      method: source_image_rapidocr
      printed_section_marker: 41. The functions of the Institute shall be to—
      source_pdf_sha256: e98ca7c423ad4fb603657b9437ffa08eed95b864668fa2c9de8dea867cd17515
      status: verified
  pipeline_stage: mapping
  source_id: D001
  status: VERIFIED
  summary: Resolved a conflicting clause by reading the original page and heading.
- candidate_ids:
  - D001-A00117
  event_type: LEGISLATIVE_LOCATOR_OCR_VERIFIED
  page_ids:
  - D001-P00038
  payload:
    after:
      evidence_quote: 'undertake research, either alone or in collaboration

        with relevant research institutions, on new

        innovations in veterinary vaccines production;'
      page_or_section: PDF p. 38; printed p. 799; §41(c)
    before:
      evidence_quote: undertake research, either alone or in collaboration wi th relevant research insti tutions, on new innovations
        in veterinary vaccines production;
      page_or_section: PDF p. 38; printed p. 799; §40(4)(c)
    locator_verification:
      candidate_sha256: de30966f2235d90ae866758013014357e45a4d8bbe482e25d581b68921d30291
      clause: 41(c)
      evidence_page_ids:
      - D001-P00038
      governing_page_id: D001-P00038
      method: source_image_rapidocr
      printed_section_marker: 41. The functions of the Institute shall be to—
      source_pdf_sha256: e98ca7c423ad4fb603657b9437ffa08eed95b864668fa2c9de8dea867cd17515
      status: verified
  pipeline_stage: mapping
  source_id: D001
  status: VERIFIED
  summary: Resolved a conflicting clause by reading the original page and heading.
- candidate_ids:
  - D001-A00118
  event_type: LEGISLATIVE_LOCATOR_OCR_VERIFIED
  page_ids:
  - D001-P00038
  payload:
    after:
      evidence_quote: 'develop and produce chemicals, media, reagents

        and biological products for use in the production

        of vaccines;'
      page_or_section: PDF p. 38; printed p. 799; §41(d)
    before:
      evidence_quote: develop and produce chemicals, media, reagents and biological products for Use in the production of
        vaccines;
      page_or_section: PDF p. 38; printed p. 799; §40(4)(d)
    locator_verification:
      candidate_sha256: a8e9bc227a45b2895122ebf9dd54d9df30abf2f078c5cabb9ffc8b9106d3e54d
      clause: 41(d)
      evidence_page_ids:
      - D001-P00038
      governing_page_id: D001-P00038
      method: source_image_rapidocr
      printed_section_marker: 41. The functions of the Institute shall be to—
      source_pdf_sha256: e98ca7c423ad4fb603657b9437ffa08eed95b864668fa2c9de8dea867cd17515
      status: verified
  pipeline_stage: mapping
  source_id: D001
  status: VERIFIED
  summary: Resolved a conflicting clause by reading the original page and heading.
- candidate_ids:
  - D001-A00119
  event_type: LEGISLATIVE_LOCATOR_OCR_VERIFIED
  page_ids:
  - D001-P00038
  - D001-P00039
  payload:
    after:
      evidence_quote: '(e) maintain a strategic vaccines reserve for the

        country;'
      page_or_section: PDF p. 39; §41(e)
    before:
      evidence_quote: (e) maintain a strategic vaccines reserve for the country;
      page_or_section: PDF p. 39; §40(4)(e)
    locator_verification:
      candidate_sha256: 92698fecd573a6ebda97c9c9a5c450528badc3c0f777def3c93b532f9ff0c72a
      clause: 41(e)
      evidence_page_ids:
      - D001-P00039
      governing_page_id: D001-P00038
      method: source_image_rapidocr
      printed_section_marker: 41. The functions of the Institute shall be to—
      source_pdf_sha256: e98ca7c423ad4fb603657b9437ffa08eed95b864668fa2c9de8dea867cd17515
      status: verified
  pipeline_stage: mapping
  source_id: D001
  status: VERIFIED
  summary: Resolved a conflicting clause by reading the original page and heading.
- candidate_ids:
  - D001-A00120
  event_type: LEGISLATIVE_LOCATOR_OCR_VERIFIED
  page_ids:
  - D001-P00038
  - D001-P00039
  payload:
    after:
      evidence_quote: '(f) serve as the custodian of master seeds for veterinary

        vaccines production in the country;'
      page_or_section: PDF p. 39; §41(f)
    before:
      evidence_quote: (f) serve as the custodian of master seeds for veterinary vaccines production in the country;
      page_or_section: PDF p. 39; §40(4)(f)
    locator_verification:
      candidate_sha256: c0a8aafb66b5f00aabd018e58af1abef09e9986f951ffcc177785ebc1d9b0f0e
      clause: 41(f)
      evidence_page_ids:
      - D001-P00039
      governing_page_id: D001-P00038
      method: source_image_rapidocr
      printed_section_marker: 41. The functions of the Institute shall be to—
      source_pdf_sha256: e98ca7c423ad4fb603657b9437ffa08eed95b864668fa2c9de8dea867cd17515
      status: verified
  pipeline_stage: mapping
  source_id: D001
  status: VERIFIED
  summary: Resolved a conflicting clause by reading the original page and heading.
- candidate_ids:
  - D001-A00026
  event_type: LEGISLATIVE_LOCATOR_REBOUND
  page_ids:
  - D001-P00015
  payload:
    after: PDF p. 15; §6(2)
    before: PDF p. 15; §6(1)
  pipeline_stage: mapping
  source_id: D001
  status: VERIFIED
  summary: Rebound the candidate locator to verified source text.
- candidate_ids:
  - D001-A00027
  event_type: LEGISLATIVE_LOCATOR_REBOUND
  page_ids:
  - D001-P00015
  payload:
    after: PDF p. 15; §6(2)(m)
    before: PDF p. 15; §6(1)(m)
  pipeline_stage: mapping
  source_id: D001
  status: VERIFIED
  summary: Rebound the candidate locator to verified source text.
- candidate_ids:
  - D001-A00028
  event_type: LEGISLATIVE_LOCATOR_REBOUND
  page_ids:
  - D001-P00015
  payload:
    after: PDF p. 15; §6(2)(n)
    before: PDF p. 15; §6(1)(n)
  pipeline_stage: mapping
  source_id: D001
  status: VERIFIED
  summary: Rebound the candidate locator to verified source text.
- candidate_ids:
  - D001-A00029
  event_type: LEGISLATIVE_LOCATOR_REBOUND
  page_ids:
  - D001-P00015
  payload:
    after: PDF p. 15; §6(2)(o)
    before: PDF p. 15; §6(1)(o)
  pipeline_stage: mapping
  source_id: D001
  status: VERIFIED
  summary: Rebound the candidate locator to verified source text.
- candidate_ids:
  - D001-A00030
  event_type: LEGISLATIVE_LOCATOR_REBOUND
  page_ids:
  - D001-P00015
  payload:
    after: PDF p. 15; §6(2)(p)
    before: PDF p. 15; §6(1)(p)
  pipeline_stage: mapping
  source_id: D001
  status: VERIFIED
  summary: Rebound the candidate locator to verified source text.
- candidate_ids:
  - D001-A00075
  event_type: LEGISLATIVE_LOCATOR_REBOUND
  page_ids:
  - D001-P00025
  payload:
    after: PDF p. 25; §18(2)
    before: PDF p. 25; §15(2)
  pipeline_stage: mapping
  source_id: D001
  status: VERIFIED
  summary: Rebound the candidate locator to verified source text.
- candidate_ids:
  - D001-A00087
  event_type: LEGISLATIVE_LOCATOR_REBOUND
  page_ids:
  - D001-P00026
  payload:
    after: PDF p. 26; §20
    before: PDF p. 26; §20(1)
  pipeline_stage: mapping
  source_id: D001
  status: VERIFIED
  summary: Rebound the candidate locator to verified source text.
- candidate_ids:
  - D001-A00115
  event_type: LEGISLATIVE_LOCATOR_REBOUND
  page_ids:
  - D001-P00038
  payload:
    after: PDF p. 38; printed p. 799; §41(a)
    before: PDF p. 38; printed p. 799; §40(4)
  pipeline_stage: mapping
  source_id: D001
  status: VERIFIED
  summary: Rebound the candidate locator to verified source text.
- candidate_ids:
  - D001-A00116
  event_type: LEGISLATIVE_LOCATOR_REBOUND
  page_ids:
  - D001-P00038
  payload:
    after: PDF p. 38; printed p. 799; §41(b)
    before: PDF p. 38; printed p. 799; §40(4)(b)
  pipeline_stage: mapping
  source_id: D001
  status: VERIFIED
  summary: Rebound the candidate locator to verified source text.
- candidate_ids:
  - D001-A00117
  event_type: LEGISLATIVE_LOCATOR_REBOUND
  page_ids:
  - D001-P00038
  payload:
    after: PDF p. 38; printed p. 799; §41(c)
    before: PDF p. 38; printed p. 799; §40(4)(c)
  pipeline_stage: mapping
  source_id: D001
  status: VERIFIED
  summary: Rebound the candidate locator to verified source text.
- candidate_ids:
  - D001-A00118
  event_type: LEGISLATIVE_LOCATOR_REBOUND
  page_ids:
  - D001-P00038
  payload:
    after: PDF p. 38; printed p. 799; §41(d)
    before: PDF p. 38; printed p. 799; §40(4)(d)
  pipeline_stage: mapping
  source_id: D001
  status: VERIFIED
  summary: Rebound the candidate locator to verified source text.
- candidate_ids:
  - D001-A00119
  event_type: LEGISLATIVE_LOCATOR_REBOUND
  page_ids:
  - D001-P00039
  payload:
    after: PDF p. 39; §41(e)
    before: PDF p. 39; §40(4)(e)
  pipeline_stage: mapping
  source_id: D001
  status: VERIFIED
  summary: Rebound the candidate locator to verified source text.
- candidate_ids:
  - D001-A00120
  event_type: LEGISLATIVE_LOCATOR_REBOUND
  page_ids:
  - D001-P00039
  payload:
    after: PDF p. 39; §41(f)
    before: PDF p. 39; §40(4)(f)
  pipeline_stage: mapping
  source_id: D001
  status: VERIFIED
  summary: Rebound the candidate locator to verified source text.
- candidate_ids:
  - D001-A00132
  event_type: LEGISLATIVE_LOCATOR_REBOUND
  page_ids:
  - D001-P00042
  payload:
    after: PDF p. 42; §46(g)
    before: PDF p. 42
  pipeline_stage: mapping
  source_id: D001
  status: VERIFIED
  summary: Rebound the candidate locator to verified source text.
- candidate_ids:
  - D001-A00137
  event_type: LEGISLATIVE_LOCATOR_REBOUND
  page_ids:
  - D001-P00043
  payload:
    after: PDF p. 43; §46
    before: PDF p. 43; §46(1)
  pipeline_stage: mapping
  source_id: D001
  status: VERIFIED
  summary: Rebound the candidate locator to verified source text.
- candidate_ids:
  - D001-A00140
  event_type: LEGISLATIVE_LOCATOR_REBOUND
  page_ids:
  - D001-P00045
  payload:
    after: PDF p. 45; §52(a)
    before: PDF p. 45
  pipeline_stage: mapping
  source_id: D001
  status: VERIFIED
  summary: Rebound the candidate locator to verified source text.
- candidate_ids:
  - D001-A00207
  event_type: LEGISLATIVE_LOCATOR_REBOUND
  page_ids:
  - D001-P00066
  payload:
    after: PDF p. 66; §99(2)(o)
    before: PDF p. 66; §99(1)(o)
  pipeline_stage: mapping
  source_id: D001
  status: VERIFIED
  summary: Rebound the candidate locator to verified source text.
- candidate_ids:
  - D001-A00208
  event_type: LEGISLATIVE_LOCATOR_REBOUND
  page_ids:
  - D001-P00066
  payload:
    after: PDF p. 66; §99(2)(q)
    before: PDF p. 66; §99(1)(q)
  pipeline_stage: mapping
  source_id: D001
  status: VERIFIED
  summary: Rebound the candidate locator to verified source text.
- candidate_ids:
  - D001-A00210
  event_type: LEGISLATIVE_LOCATOR_REBOUND
  page_ids:
  - D001-P00066
  payload:
    after: PDF p. 66; §99(2)(s)
    before: PDF p. 66; §99(1)(s)
  pipeline_stage: mapping
  source_id: D001
  status: VERIFIED
  summary: Rebound the candidate locator to verified source text.
- candidate_ids:
  - D001-A00211
  event_type: LEGISLATIVE_LOCATOR_REBOUND
  page_ids:
  - D001-P00066
  payload:
    after: PDF p. 66; §99(2)(t)
    before: PDF p. 66; §99(1)(t)
  pipeline_stage: mapping
  source_id: D001
  status: VERIFIED
  summary: Rebound the candidate locator to verified source text.
source_pdf_sha256: e98ca7c423ad4fb603657b9437ffa08eed95b864668fa2c9de8dea867cd17515
source_run: 2026-11-24_08-08-27_gpt-6-luna
```
