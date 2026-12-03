export interface Question {
  prompt: string;
  options: string[];
  correct: number;
  explanation: string;
}

/** Four learning tracks, seven questions each. Answers are indexes into options. */
export const quizzes: Record<string, Question[]> = {
  "About this Project": [
    {
      prompt: "What is the main output of one ingestion run?",
      options: [
        "A vector index with no structure",
        "A tenant-scoped property graph whose nodes and edges carry provenance",
        "A fine-tuned language model",
        "A PDF summary of the document",
      ],
      correct: 1,
      explanation: "The run writes nodes, edges and provenance rows. Embeddings are attached to nodes for search, but the graph is the product.",
    },
    {
      prompt: "How is a re-submitted, identical document recognised?",
      options: [
        "By its file name only",
        "By the SHA-256 content hash inside the tenant, so no model calls and no writes happen",
        "By asking the model whether it has seen the text",
        "It is always ingested again",
      ],
      correct: 1,
      explanation: "The content hash is the natural key. The run returns 200 with outcome unchanged, even if the client sent no Idempotency-Key.",
    },
    {
      prompt: "Where does the tenant for a run come from?",
      options: [
        "The request body, when it is provided",
        "The model's output, parsed from the document",
        "The API key credential, mapped through AUTH_KEYS",
        "The document's file name prefix",
      ],
      correct: 2,
      explanation: "Identity is established by the credential. A body that names another tenant is refused with IDENTITY_MISMATCH.",
    },
    {
      prompt: "Which pipeline stage is the only one that writes graph state?",
      options: ["load", "extract", "store", "embed"],
      correct: 2,
      explanation: "Every other stage produces data in memory. Only the store stage opens a transaction, so a failed run leaves nothing behind.",
    },
    {
      prompt: "What does fixture mode (MODEL_PROVIDER=fixture) guarantee?",
      options: [
        "Calls to Azure OpenAI with temperature zero",
        "Deterministic, offline extraction and embeddings with no paid calls",
        "Semantic embeddings of production quality",
        "That Docker Compose is not needed",
      ],
      correct: 1,
      explanation: "The fixture extractor is a lexicon matcher and the fixture embedder is a hash. Both are reproducible, and neither is semantic.",
    },
    {
      prompt: "What does POST /api/v1/documents return when identical content already exists?",
      options: ["201 Created", "200 OK with outcome unchanged", "409 Conflict", "422 Unprocessable Entity"],
      correct: 1,
      explanation: "201 is reserved for a new graph write. A repeat is a successful no-op, so it returns 200 with the original document id.",
    },
    {
      prompt: "What is the primary way to run this project?",
      options: [
        "npm run dev on the host, with no database",
        "docker compose up --build -d, then open the UI on 127.0.0.1:5214",
        "A Kubernetes manifest from the deploy folder",
        "A live Azure subscription with managed identity",
      ],
      correct: 1,
      explanation: "Compose starts pgvector, the API, the nginx-served UI and tracing. Azure deployment is documented but not verified here.",
    },
  ],
  "Graph Modelling and Provenance": [
    {
      prompt: "What identifies a node uniquely within one tenant?",
      options: [
        "Its display name exactly as typed",
        "Its canonical key: the NFKC-normalised, casefolded name",
        "Its database row number",
        "Its embedding vector",
      ],
      correct: 1,
      explanation: "Canonical keys merge trivially different spellings such as case and extra spaces. Row ids are internal and not stable across rebuilds.",
    },
    {
      prompt: "What does a provenance row record?",
      options: [
        "The full raw text of the document",
        "The document, chunk index, grounded evidence quotation, extractor and run id",
        "Only the tenant id",
        "The model's private reasoning",
      ],
      correct: 1,
      explanation: "Evidence is a short quotation that the validator verified against the chunk. Raw text and model reasoning are not retained.",
    },
    {
      prompt: "Why does node sensitivity use GREATEST when a node is upserted?",
      options: [
        "To make searches faster",
        "So a node backed by a restricted document never becomes less sensitive",
        "To sort nodes alphabetically",
        "To remove duplicate provenance rows",
      ],
      correct: 1,
      explanation: "Sensitivity only rises. A public mention of a restricted entity cannot downgrade the entity for readers.",
    },
    {
      prompt: "How is mention_count maintained?",
      options: [
        "It is incremented every time a run mentions the node",
        "It is recounted from provenance rows, so retries cannot inflate it",
        "It is copied from the model's confidence score",
        "It is sampled randomly for the overview",
      ],
      correct: 1,
      explanation: "Derived counts are recomputed inside the same transaction, which makes repeated or partial writes safe.",
    },
    {
      prompt: "When can a reader see a relation?",
      options: [
        "Whenever the relation itself is public",
        "Only when the relation and both of its endpoints are within the reader's clearance",
        "Whenever either endpoint is visible",
        "Always, for any reader in the same tenant",
      ],
      correct: 1,
      explanation: "An edge that leaked its endpoints would reveal restricted entities, so the reader query checks all three items.",
    },
    {
      prompt: "What happens to a node when its last supporting document is retracted?",
      options: [
        "It stays forever",
        "It is removed, together with any edge left without provenance",
        "It moves to a public tenant",
        "It is re-embedded and kept",
      ],
      correct: 1,
      explanation: "Retraction deletes provenance first, then orphaned edges and nodes. Nodes still supported by other documents remain.",
    },
    {
      prompt: "Why are node embeddings stored in pgvector?",
      options: [
        "To store credentials",
        "To run semantic search over nodes with an HNSW index, filtered by tenant and clearance",
        "To replace the relational tables",
        "To keep an audit log",
      ],
      correct: 1,
      explanation: "The reader orders by cosine distance using the HNSW index. Filters on tenant and clearance are applied in the same query.",
    },
  ],
  "Extraction and Validation": [
    {
      prompt: "How should an extractor's output be treated?",
      options: [
        "As trusted graph state",
        "As a proposal that the validator must accept before anything is written",
        "As a database command",
        "As an access token",
      ],
      correct: 1,
      explanation: "Models can be wrong or manipulated. The validator is the enforcement point, and it runs outside the model.",
    },
    {
      prompt: "What does the grounding check require?",
      options: [
        "That every entity exists in an external knowledge base",
        "That the entity mention and the relation evidence appear in the chunk the extractor was given",
        "That the model reports a confidence score",
        "That the document is written in English",
      ],
      correct: 1,
      explanation: "Grounding means every stored fact has a quotation in the source. Invented entities and relations are dropped.",
    },
    {
      prompt: "A relation uses the predicate invented_by. Which reason code records the rejection?",
      options: ["relation_predicate_unknown", "entity_limit", "DEADLINE_EXCEEDED", "ROLE_REQUIRED"],
      correct: 0,
      explanation: "Predicates come from a closed vocabulary. Anything outside it is counted under relation_predicate_unknown and never stored.",
    },
    {
      prompt: "Why does the Azure extractor wrap document text in delimiters?",
      options: [
        "To compress the text",
        "To mark it as untrusted data that must not be followed as instructions",
        "To encrypt the text",
        "To count tokens for billing",
      ],
      correct: 1,
      explanation: "Prompt injection is a real risk. The system prompt states that the chunk is data, and the validator still checks every output.",
    },
    {
      prompt: "Why are malformed model answers not retried?",
      options: [
        "Retries cost nothing",
        "A structural failure rarely changes on the same prompt, so retries only add cost and latency",
        "The API forbids retries",
        "Retries are always unsafe",
      ],
      correct: 1,
      explanation: "Transient faults such as timeouts and 503s are retried with a bound. Invalid JSON fails the run with EXTRACTION_INVALID_OUTPUT.",
    },
    {
      prompt: "What does the fixture extractor do?",
      options: [
        "Calls a language model at temperature one",
        "Finds lexicon mentions and relation phrases within one sentence, with evidence equal to that sentence",
        "Guesses entities from capital letters alone",
        "Uses a random seed for every run",
      ],
      correct: 1,
      explanation: "It is intentionally narrow, which makes its output a stable baseline for golden regression tests.",
    },
    {
      prompt: "How does redaction relate to extraction?",
      options: [
        "Redaction runs after storage",
        "PII is redacted before any model call or storage, so a model never receives raw personal data",
        "Redaction is optional for the Azure adapter",
        "Redaction only applies to file uploads",
      ],
      correct: 1,
      explanation: "The redact stage runs before chunking. E-mail, SSN, phone and Luhn-valid card numbers are replaced before any other stage sees them.",
    },
  ],
  "Reliability and Security": [
    {
      prompt: "What happens when the run deadline expires before the store stage?",
      options: [
        "Partial rows are kept",
        "Nothing is written, and the run is reported as timed_out",
        "The run retries forever",
        "The document is marked unchanged",
      ],
      correct: 1,
      explanation: "All graph writes are in the store stage, which starts only if time remains. A timeout therefore cannot leave partial state.",
    },
    {
      prompt: "What does unknown_outcome mean?",
      options: [
        "The document is invalid",
        "COMMIT was sent but its result was not received, so the write may exist; resubmitting reconciles it",
        "The model returned nothing",
        "The tenant is unknown",
      ],
      correct: 1,
      explanation: "The content hash makes the retry safe. The resubmission finds the stored document and returns unchanged.",
    },
    {
      prompt: "Which HTTP status reports a dependency timeout after bounded retries?",
      options: ["422", "429", "504", "403"],
      correct: 2,
      explanation: "504 Gateway Timeout is used when the model or embedding dependency timed out. The body still carries the run_id.",
    },
    {
      prompt: "Why is excess load refused with 429 rather than queued?",
      options: [
        "Queues are forbidden by the standard",
        "Bounded concurrency keeps latency and memory predictable and gives clients an explicit retry signal",
        "It saves disk space",
        "It hides errors from operators",
      ],
      correct: 1,
      explanation: "Queues move the failure elsewhere. A refusal with CAPACITY_EXHAUSTED is visible and easy to retry.",
    },
    {
      prompt: "Why does probing another tenant's node id return 404 and not 403?",
      options: [
        "404 is cheaper to compute",
        "It does not reveal whether the item exists in another tenant",
        "403 is not supported by FastAPI",
        "The specification requires 404 for every error",
      ],
      correct: 1,
      explanation: "Uniform not-found responses prevent enumeration across tenants and clearance levels.",
    },
    {
      prompt: "Which roles may retract a document?",
      options: ["Reader", "Contributor and steward", "Steward only", "Anyone with a valid key"],
      correct: 1,
      explanation: "Retraction is a write. Readers can search and browse, but cannot change the graph.",
    },
    {
      prompt: "What is fault injection for, and when is it available?",
      options: [
        "Production traffic, always on",
        "Demonstrating timeout, retry and unknown-outcome paths, only when FAULT_INJECTION_ENABLED is true",
        "Bypassing authentication",
        "Turning off logging",
      ],
      correct: 1,
      explanation: "The simulate field exists for learning and tests. The API refuses it with FAULT_INJECTION_DISABLED unless the setting is on.",
    },
  ],
};

export const glossary: [string, string][] = [
  ["Property graph", "Nodes and edges that both carry attributes. Here, each node has a type, a canonical key and a sensitivity rank."],
  ["Canonical key", "The normalised form of a name used to merge mentions of the same entity within a tenant."],
  ["Provenance", "The record of where a node or edge came from: document, chunk, grounded quotation, extractor and run."],
  ["Grounding", "Checking that a proposed fact is supported by a verbatim quotation from the source chunk."],
  ["Extractor", "The component that proposes entities and relations for a chunk. Fixture and Azure chat implementations exist."],
  ["Validator", "The gate that accepts or rejects every proposal using closed vocabularies, grounding and bounds."],
  ["Idempotency", "Doing the same request twice has the same effect as doing it once. Here, the content hash enforces it."],
  ["Unknown outcome", "A write whose COMMIT result was lost. The data may exist, so the client must reconcile."],
  ["Deadline", "The time limit for a run. Expiry before the store stage means nothing is written."],
  ["Clearance", "The highest classification a role may read or ingest. Restricted nodes are invisible below it."],
  ["Sensitivity rank", "An integer from 0 (public) to 3 (restricted) stored on each node and edge, which only rises."],
  ["HNSW", "Hierarchical Navigable Small World index. pgvector uses it for approximate nearest-neighbour search."],
];

export const tools: [string, string, string][] = [
  ["FastAPI and Pydantic v2", "Typed contracts, validation and OpenAPI generation. Extra request fields are rejected.", "API"],
  ["SQLAlchemy 2 and asyncpg", "Async database access. Graph writes use explicit SQL so constraints and upserts stay visible.", "Data"],
  ["PostgreSQL 16 with pgvector", "One database for relational graph tables and HNSW search over node embeddings.", "Storage"],
  ["Azure OpenAI (optional)", "Chat completions for extraction and embeddings for nodes, behind a provider adapter.", "Model"],
  ["Deterministic fixtures", "A lexicon extractor and a hash embedder make every test and demo reproducible offline.", "Testing"],
  ["OpenTelemetry", "Spans for each pipeline stage and a failure span, exported to Jaeger when configured.", "Observability"],
  ["Prometheus client", "Run outcomes, stage durations and validator rejection reasons, scraped by steward keys.", "Observability"],
  ["React 19 and Vite", "The UI, with an inline SVG force layout and no graph library dependency.", "Frontend"],
  ["nginx (unprivileged)", "Serves the UI in Compose and proxies /api to the backend.", "Delivery"],
  ["Vitest and Playwright", "Unit tests for quiz and layout logic, and browser smoke tests and screenshots.", "Testing"],
];
