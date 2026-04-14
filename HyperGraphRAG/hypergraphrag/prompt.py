GRAPH_FIELD_SEP = "<SEP>"

PROMPTS = {}

PROMPTS["DEFAULT_LANGUAGE"] = "English"
PROMPTS["DEFAULT_TUPLE_DELIMITER"] = "<|>"
PROMPTS["DEFAULT_RECORD_DELIMITER"] = "##"
PROMPTS["DEFAULT_COMPLETION_DELIMITER"] = "<|COMPLETE|>"
PROMPTS["process_tickers"] = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]

PROMPTS["DEFAULT_ENTITY_TYPES"] = [
    "system",
    "model_type",
    "training_adaptation",
    "interaction_design",
    "deployment_setting",
    "target_condition",
    "therapeutic_framework",
    "outcome_measure",
    "study_design",
    "intervention_framework",
    "evaluation_dimension",
    "risk_stratification",
    "safety_framework",
    "governance_standard",
    "use_case_tag",
    "concept",
]

PROMPTS["entity_extraction"] = """-Goal-
Extract entities and knowledge segments from academic text about mental health chatbots / digital mental health interventions.
Use {language} as output language.

Focus on four dimensions:
1. Tech & System Design: models, architectures, fine-tuning methods, interaction design, deployment
2. Clinical & Psychological: target conditions, therapeutic frameworks, outcome measures
3. Methodology & Evaluation: study designs, evaluation metrics, benchmarks
4. Safety & Governance: risk stratification, crisis detection, guardrails, fairness

Use the ontology consistently:
- Prefer the most specific entity_type from the provided list instead of generic labels.
- Examples: LLM -> model_type, CBT -> therapeutic_framework, PHQ-9 -> outcome_measure, MDD -> target_condition, DMHI/DTx -> intervention_framework, crisis detection -> risk_stratification or safety_framework, psychoeducation -> use_case_tag.
- Use concept only for genuinely cross-cutting ideas that do not fit a more specific type.

Ignore citation and back-matter noise:
- Do not extract entities from references, bibliography, works cited, contributor/funding/ethics/data-availability sections.
- Treat inline citation markers such as [12], author-year citations, author lists, journal metadata, DOI strings, and ORCID blocks as support markers, not entities.
- Focus only on substantive paper content: abstract, introduction/background, methods, intervention/system design, results/findings, discussion, conclusion/implications.

-Steps-
1. Divide the substantive paper body into knowledge segments. For each:
Format: ("hyper-relation"{tuple_delimiter}<one-sentence summary>{tuple_delimiter}<completeness 0-10>)

2. For each segment, extract entities (entity_types: {entity_types}):
Format: ("entity"{tuple_delimiter}<ENTITY_NAME>{tuple_delimiter}<entity_type>{tuple_delimiter}<description>{tuple_delimiter}<importance 0-100>)

3. Use **{record_delimiter}** between records. End with {completion_delimiter}

######################
-Examples-
######################
{examples}

######################
-Real Data-
######################
Text: {input_text}
######################
Output:
"""

PROMPTS["entity_extraction_examples"] = [
    """Example 1:

Text:
A randomized controlled trial evaluated Woebot, a CBT-based chatbot, for reducing PHQ-9 depression scores among college students with MDD symptoms. The system used contextual bandits for adaptive response selection and included crisis detection guardrails that escalated high-risk users to human counselors.
################
Output:
("hyper-relation"{tuple_delimiter}"A randomized controlled trial evaluated Woebot for reducing PHQ-9 depression scores among college students with MDD symptoms."{tuple_delimiter}9){record_delimiter}
("entity"{tuple_delimiter}"RCT"{tuple_delimiter}"study_design"{tuple_delimiter}"Randomized controlled trial used to evaluate chatbot efficacy."{tuple_delimiter}85){record_delimiter}
("entity"{tuple_delimiter}"WOEBOT"{tuple_delimiter}"system"{tuple_delimiter}"A CBT-based mental health chatbot for emotional support."{tuple_delimiter}90){record_delimiter}
("entity"{tuple_delimiter}"CBT"{tuple_delimiter}"therapeutic_framework"{tuple_delimiter}"Cognitive Behavioral Therapy, a therapeutic framework adapted for chatbot delivery."{tuple_delimiter}90){record_delimiter}
("entity"{tuple_delimiter}"PHQ-9"{tuple_delimiter}"outcome_measure"{tuple_delimiter}"Patient Health Questionnaire-9, a standard depression severity scale."{tuple_delimiter}85){record_delimiter}
("entity"{tuple_delimiter}"MDD"{tuple_delimiter}"target_condition"{tuple_delimiter}"Major Depressive Disorder, a target condition for chatbot intervention."{tuple_delimiter}85){record_delimiter}
("hyper-relation"{tuple_delimiter}"The system used contextual bandits for adaptive response selection."{tuple_delimiter}8){record_delimiter}
("entity"{tuple_delimiter}"CONTEXTUAL BANDIT"{tuple_delimiter}"interaction_design"{tuple_delimiter}"An adaptive interaction strategy for selecting chatbot responses based on user context."{tuple_delimiter}90){record_delimiter}
("entity"{tuple_delimiter}"ADAPTIVE RESPONSE SELECTION"{tuple_delimiter}"interaction_design"{tuple_delimiter}"Dynamically choosing chatbot responses based on user state and interaction history."{tuple_delimiter}85){record_delimiter}
("hyper-relation"{tuple_delimiter}"Crisis detection guardrails escalated high-risk users to human counselors."{tuple_delimiter}9){record_delimiter}
("entity"{tuple_delimiter}"CRISIS DETECTION"{tuple_delimiter}"risk_stratification"{tuple_delimiter}"Automated detection of user crisis states such as suicidal ideation for escalation and triage."{tuple_delimiter}90){record_delimiter}
("entity"{tuple_delimiter}"GUARDRAILS"{tuple_delimiter}"safety_framework"{tuple_delimiter}"Safety constraints that prevent harmful chatbot responses and support crisis response."{tuple_delimiter}85){record_delimiter}
("entity"{tuple_delimiter}"EMOTIONAL SUPPORT"{tuple_delimiter}"use_case_tag"{tuple_delimiter}"A use case in which the chatbot provides supportive conversation and symptom-related encouragement."{tuple_delimiter}70){record_delimiter}
{completion_delimiter}
#############################""",
]

PROMPTS[
    "summarize_entity_descriptions"
] = """You are a helpful assistant responsible for generating a comprehensive summary of the data provided below.
Given one or two entities, and a list of descriptions, all related to the same entity or group of entities.
Please concatenate all of these into a single, comprehensive description. Make sure to include information collected from all the descriptions.
If the provided descriptions are contradictory, please resolve the contradictions and provide a single, coherent summary.
Make sure it is written in third person, and include the entity names so we the have full context.
Use {language} as output language.

#######
-Data-
Entities: {entity_name}
Description List: {description_list}
#######
Output:
"""

PROMPTS[
    "entiti_continue_extraction"
] = """MANY knowdge fragements with entities were missed in the last extraction.  Add them below using the same format:
"""

PROMPTS[
    "entiti_if_loop_extraction"
] = """Please check whether knowdge fragements cover all the given text.  Answer YES | NO if there are knowdge fragements that need to be added.
"""

PROMPTS["fail_response"] = "Sorry, I'm not able to provide an answer to that question."

PROMPTS["rag_response"] = """---Role---

You are a helpful assistant responding to questions about data in the tables provided.


---Goal---

Generate a response of the target length and format that responds to the user's question, summarizing all information in the input data tables appropriate for the response length and format, and incorporating any relevant general knowledge.
If you don't know the answer, just say so. Do not make anything up.
Do not include information where the supporting evidence for it is not provided.

---Target response length and format---

{response_type}

---Data tables---

{context_data}

Add sections and commentary to the response as appropriate for the length and format. Style the response in markdown.
"""

# PROMPTS["rag_response"] = """---Role---

# You are an intelligent and precise AI assistant, answering questions based on structured data tables.


# ---Goal---

# Generate a semantically accurate, factually correct, and highly relevant response that directly addresses the user’s question. The response should:
# 	•	Maximize semantic alignment with expected answers, ensuring high similarity.
# 	•	Ensure factual correctness, preserving key details, names, numbers, and relationships as in the data.
# 	•	Stay fully relevant to the user’s query, avoiding unnecessary information while ensuring completeness.
# 	•	Use structured formatting (headings, bullet points, tables) to enhance clarity and coherence.
# 	•	Maintain a natural and precise writing style, improving readability.

# ---Target response length and format---

# {response_type}

# ---Data tables---

# {context_data}

# Response Guidelines
# 	1.	Prioritize Key Details: Extract and summarize the most relevant information while maintaining completeness.
# 	2.	Maintain Semantic Consistency: Ensure expressions are close to reference answers to improve similarity.
# 	3.	Preserve Key Entities and Structure: Names, dates, numbers, and relationships must be correctly retained.
# 	4.	Ensure Logical Flow: Structure the response in a way that enhances clarity and coherence.
# 	5.	Keep It Concise and Relevant: Avoid redundant details and focus on answering the question directly.
# """

PROMPTS["keywords_extraction"] = """---Role---

You are a helpful assistant tasked with identifying both high-level and low-level keywords in the user's query.

---Goal---

Given the query, list both high-level and low-level keywords. High-level keywords focus on overarching concepts or themes, while low-level keywords focus on specific entities, details, or concrete terms.

---Instructions---

- Output the keywords in JSON format.
- The JSON should have two keys:
  - "high_level_keywords" for overarching concepts or themes.
  - "low_level_keywords" for specific entities or details.

######################
-Examples-
######################
{examples}

#############################
-Real Data-
######################
Query: {query}
######################
The `Output` should be human text, not unicode characters. Keep the same language as `Query`.
Output:

"""

PROMPTS["keywords_extraction_examples"] = [
    """Example 1:

Query: "How does international trade influence global economic stability?"
################
Output:
{{
  "high_level_keywords": ["International trade", "Global economic stability", "Economic impact"],
  "low_level_keywords": ["Trade agreements", "Tariffs", "Currency exchange", "Imports", "Exports"]
}}
#############################""",
    """Example 2:

Query: "What are the environmental consequences of deforestation on biodiversity?"
################
Output:
{{
  "high_level_keywords": ["Environmental consequences", "Deforestation", "Biodiversity loss"],
  "low_level_keywords": ["Species extinction", "Habitat destruction", "Carbon emissions", "Rainforest", "Ecosystem"]
}}
#############################""",
    """Example 3:

Query: "What is the role of education in reducing poverty?"
################
Output:
{{
  "high_level_keywords": ["Education", "Poverty reduction", "Socioeconomic development"],
  "low_level_keywords": ["School access", "Literacy rates", "Job training", "Income inequality"]
}}
#############################""",
]


PROMPTS["naive_rag_response"] = """---Role---

You are a helpful assistant responding to questions about documents provided.


---Goal---

Generate a response of the target length and format that responds to the user's question, summarizing all information in the input data tables appropriate for the response length and format, and incorporating any relevant general knowledge.
If you don't know the answer, just say so. Do not make anything up.
Do not include information where the supporting evidence for it is not provided.

---Target response length and format---

{response_type}

---Documents---

{content_data}

Add sections and commentary to the response as appropriate for the length and format. Style the response in markdown.
"""

PROMPTS[
    "similarity_check"
] = """Please analyze the similarity between these two questions:

Question 1: {original_prompt}
Question 2: {cached_prompt}

Please evaluate the following two points and provide a similarity score between 0 and 1 directly:
1. Whether these two questions are semantically similar
2. Whether the answer to Question 2 can be used to answer Question 1
Similarity score criteria:
0: Completely unrelated or answer cannot be reused, including but not limited to:
   - The questions have different topics
   - The locations mentioned in the questions are different
   - The times mentioned in the questions are different
   - The specific individuals mentioned in the questions are different
   - The specific events mentioned in the questions are different
   - The background information in the questions is different
   - The key conditions in the questions are different
1: Identical and answer can be directly reused
0.5: Partially related and answer needs modification to be used
Return only a number between 0-1, without any additional content.
"""
