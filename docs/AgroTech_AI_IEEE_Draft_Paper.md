| Nirmeet Upare<br>CESE-B<br>Vishwakarma Institute of Technology<br>Pune, Maharashtra, India<br>nirmeet.1251080177@vit.edu | Vishwaraj Parade<br>CESE-B<br>Vishwakarma Institute of Technology<br>Pune, Maharashtra, India<br>vishwaraj.1251080200@vit.edu | Amrut Patil<br>CESE-B<br>Vishwakarma Institute of Technology<br>Pune, Maharashtra, India<br>amrut.1251080@vit.edu |
| :--- | :--- | :--- |
| **Tanishka Jagtab**<br>CESE-B<br>Vishwakarma Institute of Technology<br>Pune, Maharashtra, India<br>tanishka.1251080307@vit.edu | **Dr. Namrata Wasatkar (Guide)**<br>CESE-B<br>Vishwakarma Institute of Technology<br>Pune, Maharashtra, India<br>namrata.wasatkar@vit.edu | |

# AgroTech AI – An Intelligent Conversational Assistant for Precision Farming

**Abstract—**Making timely agronomic and financial decisions across scattered agricultural sources is difficult for smallholder farmers, especially when language and connectivity barriers exist. Existing agricultural applications either operate as disconnected single-purpose tools, rely exclusively on cloud-hosted large language models (LLMs) that hallucinate market rates, or produce forced disease labels from unclear leaf images. This paper presents **AgroTech AI**, a full-stack intelligent conversational assistant and precision-farming decision support system built with a React 19 frontend and a modular 10-router FastAPI backend. The system integrates four primary modes of farmer interaction and decision support: (1) a trilingual (English, Hindi, and Marathi) conversational assistant backed by a 55-crop Retrieval-Augmented Generation (RAG) catalog and a four-tier LLM fallback chain (Ollama, Google Gemini, Hugging Face, and a deterministic offline engine); (2) local and cloud speech-to-text transcription (`faster-whisper` and OpenAI Whisper); (3) uncertainty-gated multimodal plant disease diagnosis (Ollama vision models with MobileNetV2 fallback); and (4) explainable multi-factor crop recommendation and plan-linked budget optimization grounded in Maharashtra 2018–19 Cost-C benchmarks and 34-district production records, alongside Open-Meteo 7-day weather forecasts, AGMARKNET mandi prices, and a WebSocket-based direct farmer–buyer portal. A structured nine-scenario test plan (`T1`–`T9`) covering multilingual chat, voice ASR, low-quality leaf rejection, crop-to-budget transfer, and buyer negotiation is presented for systematic evaluation.

**Keywords—**Precision Agriculture, Conversational AI, Retrieval-Augmented Generation, Plant Disease Diagnosis, Multilingual Speech Recognition, Crop Recommendation, Decision Support Systems

---

## 1. Introduction
Farming across India increasingly requires coordinating decisions over soil compatibility, seasonal weather shifts, foliar diseases, input budgeting, and volatile wholesale market prices. This process poses significant operational challenges for smallholder farmers who lack access to consolidated, localized advisory services and must instead navigate fragmented websites, static pamphlets, or unverified word-of-mouth recommendations.

Affordable mobile browsers, open-weight local language models, quantized speech recognition, and public agro-meteorological APIs have made intelligent agricultural assistants practical. Early digital farming tools focus on isolated features such as weather forecasting or static crop encyclopedias [7], [9]. Leaf disease classifiers trained on curated datasets such as PlantVillage achieve strong accuracy in controlled settings [1], [2], yet field photographs suffer from blur, poor lighting, and clutter. Meanwhile, general-purpose chatbots often hallucinate mandi prices or issue generic refusals when asked localized farming questions.

This paper highlights the design and implementation of **AgroTech AI** in an integrated, local-first, and cost-efficient software framework. The key contributions of this work are: (i) a unified precision-farming assistant incorporating multilingual text chat (English, Hindi, and Marathi), voice transcription, leaf image and symptom diagnosis, and multi-factor crop recommendation; (ii) control mechanisms and flowcharts for four-tier LLM fallback, uncertainty-gated disease screening, and farmer-confirmed crop-to-budget allocation; (iii) live integration of Open-Meteo 7-day weather forecasts, AGMARKNET wholesale mandi quotes, Maharashtra 2018–19 Cost-C benchmarks, and real-time WebSocket buyer negotiation; and (iv) a structured nine-scenario testing procedure (`T1`–`T9`) covering local/cloud fallback, low-confidence image abstention, and end-to-end farm planning.

This paper is organized as follows. Literature review is discussed in Section II, Problem statement & objectives is discussed in Section III, Proposed system and approach is discussed in Section IV, System design and architecture is discussed in Section V, Implementation is discussed in Section VI, Tests and results is discussed in Section VII, Discussion is covered in Section VIII, Future scope in Section IX, and Conclusion in Section X.

---

## II. Relevant Literature

### A. Conversational Assistants and RAG in Agriculture
Tzachor *et al.* [7] examine the opportunities and risks of deploying large language models in agricultural extension, highlighting risks of hallucinated dosages, stale recommendations, and linguistic exclusion. Retrieval-Augmented Generation (RAG), introduced by Lewis *et al.* [4], mitigates factual drift by conditioning generation on retrieved domain records. However, generic RAG pipelines rarely combine live government mandi feeds, regional transliteration aliases, and deterministic offline fallbacks within a single farm workspace.

### B. Automated Plant Disease Detection
Hughes and Salathé [1] introduced the PlantVillage repository for image-based plant pathology, enabling deep neural architectures such as Mohanty *et al.* [2] and lightweight MobileNetV2 backbones by Sandler *et al.* [3]. While lightweight convolutional classifiers perform well on centered leaves, they frequently assign overconfident labels to out-of-distribution or poorly lit field photos. Multimodal vision-language models (VLMs) such as LLaVA [6] allow structured visual inspection and explicit abstention when image quality is insufficient.

### C. Multilingual Speech Recognition
Voice accessibility reduces literacy barriers in rural settings. Radford *et al.* [5] demonstrated that weakly supervised multilingual models (Whisper) achieve robust transcription across diverse languages including Hindi and Marathi. Quantized CTranslate2 engines (`faster-whisper`) further permit CPU-only local execution without recurring cloud fees or external audio transmission.

### D. Crop Recommendation and Market-Linked Planning
Pudumalar *et al.* [8] apply machine-learning ensembles to soil and climate attributes for crop recommendation. Similarly, state agricultural agencies such as ICAR [9] and the Maharashtra Directorate of Economics and Statistics (DES) [10] publish crop advisories and Cost-C cultivation benchmarks. Nevertheless, existing recommendation models rarely enforce minimum field-evidence gates or transfer farmer-confirmed acreage directly into a crop-wise budget optimizer and buyer marketplace.

**TABLE I: Overview of existing literature and gap**

| Category | Refs. | Typical emphasis | Gap relevant to this work |
| :--- | :--- | :--- | :--- |
| Agri LLM / RAG | [4], [7] | Knowledge-grounded Q&A | Lacks trilingual aliases, live mandi bypass, and offline fallback |
| Disease CNNs / VLMs | [1]–[3], [6] | Leaf classification and visual reasoning | Forced predictions on blurry/non-plant photos; unsafe dosing |
| Multilingual ASR | [5] | Cross-lingual speech transcription | Not coupled with local UI translation and farm context |
| Crop & Cost Data | [8]–[10] | Soil-climate matching and Cost-C reports | Disconnected from farmer land allocation and budget tools |
| Proposed work | — | Trilingual RAG + ASR, gated VLM diagnosis, crop/budget | Unified, local-first FastAPI + React decision platform |

**Conclusion:** In summary, existing literature largely treats conversational advisory, speech transcription, disease classification, crop recommendation, and market linkage as independent problems. AgroTech AI bridges this gap by unifying all modules around a persistent farmer profile while preserving strict uncertainty gates and offline resilience.

---

## III. Problem Statement and Objectives
Managing a farm across an entire crop cycle requires fragmented lookups across weather bulletins, soil guides, disease references, cost estimates, and mandi price portals. Existing digital tools either lack regional-language voice accessibility, depend exclusively on paid cloud APIs, or present unverified AI guesses as guaranteed advice.

The objective is to design and implement an intelligent conversational assistant for precision farming that supports: (i) multilingual text and voice interaction across English, Hindi, and Marathi; (ii) uncertainty-aware leaf photo and symptom-based disease screening; (iii) transparent, evidence-gated crop recommendation linked directly to per-acre cultivation budgeting; and (iv) live local weather, AGMARKNET wholesale market retrieval, and real-time farmer–buyer communication. The system targets a local-first open-source deployment with optional cloud escalation and clear distinction between historical benchmarks, live records, and AI alternatives.

---

## IV. Proposed System and Approach

### A. System Description
The AgroTech AI architecture connects multimodal farmer inputs and verified agricultural datasets through a modular FastAPI backend orchestrator, as shown in Fig. 1. It combines user input channels (trilingual text chat, browser audio capture, leaf photo upload, and field/budget forms), knowledge and live external feeds (`crop_catalog.json`, Maharashtra 34-district production records, Open-Meteo weather, and AGMARKNET prices), local and cloud inference engines (Ollama, `faster-whisper`, Gemini, Hugging Face), and output modules (personalized decision workspace and live buyer desk). Table II summarizes the functional modules.

![Fig. 1. High-level system architecture of AgroTech AI.](figures/fig1_system_overview.png)  
*Fig. 1. High-level system architecture of AgroTech AI.*

**TABLE II: Functional modules of the proposed system**

| Module | Inputs | Outputs / action |
| :--- | :--- | :--- |
| Conversational RAG | Text/voice query, language, farmer profile | Grounded trilingual answer across 4-tier LLM chain |
| Voice ASR | Browser audio (WebM, WAV, MP3, etc.) | English, Hindi, or Marathi transcript (`faster-whisper` / Whisper) |
| Disease screening | Leaf photo, crop hint, or symptom text | `identified`, `uncertain`, or `not_plant` + verified care |
| Crop & Budget | Season, soil, pH, water, area, budget | Ranked crop fit + farmer-confirmed Cost-C budget plan |
| Weather & Market | Location string, commodity, district | 7-day Open-Meteo forecast; AGMARKNET modal prices |
| Buyer desk | Crop lot details, chat text, media | Real-time WebSocket negotiation via `/buyer-portal` |

### B. Operating Methodology
System operation proceeds across four continuous stages represented in Fig. 4, while mode transitions across conversational, diagnostic, planning, offline/abstention, and buyer negotiation states are depicted in Fig. 5. In the initialization stage, the farmer authenticates and loads saved soil, water, location, and crop parameters. In the multimodal input and context stage, voice audio is transcribed if needed and live Open-Meteo weather, AGMARKNET mandi quotes, and 55-crop catalog records are retrieved. In the core analytical stage, queries route to the 4-tier RAG assistant, disease gate, or multi-factor crop/budget planner. Finally, in the persistence and market stage, confirmed crop allocations, farm history, reports, and WebSocket buyer negotiations are saved atomically.

![Fig. 4. Workflow process of the AgroTech AI decision support system.](figures/fig4_workflow.png)  
*Fig. 4. Workflow process of the AgroTech AI decision support system.*

![Fig. 5. Diagram of control and decision states illustrating different modes and transitions.](figures/fig5_state_diagram.png)  
*Fig. 5. Diagram of control and decision states illustrating different modes and transitions.*

---

## V. System Design and Architecture

### A. System and Data Architecture
The internal service block diagram is illustrated in Fig. 2 and its component inventory is listed in Table III. FastAPI (`backend/main.py`) acts as the central orchestrator exposing 10 modular routers. Local JSON datasets provide 55 structured crop profiles (`crop_catalog.json`), 34-district Maharashtra production statistics (`maharashtra_district_crop_production.json`), and 35 Cost-C cultivation benchmarks. Authentication uses PBKDF2-SHA256 password hashing (310,000 iterations) and HMAC-SHA256 signed `v1` bearer tokens, while state updates use atomic temporary-file writes with `os.fsync` and `os.replace`.

![Fig. 2. Block diagram of the AgroTech AI backend and service modules.](figures/fig2_block_diagram.png)  
*Fig. 2. Block diagram of the AgroTech AI backend and service modules.*

**TABLE III: System components and specifications status**

| Component | Function | Status |
| :--- | :--- | :--- |
| FastAPI Core (10 routers) | Central API orchestration | Specified / Implemented |
| React 19 Workspace | 20+ farmer & admin views | Specified / Implemented |
| Standalone Buyer Portal | HTML5/CSS3 live buyer desk | Specified / Implemented |
| Ollama (`llama3.1`, `llava`) | Local LLM, VLM & UI translation | Specified / Implemented |
| `faster-whisper` + PyAV | Local CPU ASR (`int8`) | Specified / Implemented |
| Cloud Fallbacks | Gemini 3.8, HF Qwen2.5 / MobileNetV2, OpenAI Whisper | Optional (API key) |
| Open-Meteo & AGMARKNET | 7-day weather; daily mandi quotes | Integrated |
| `crop_catalog.json` | 55-crop agronomy & pest DB | Specified / Implemented |
| MH Production & Cost-C | 34 districts & 35 crop cost benchmarks | Specified / Implemented |
| PBKDF2 / HMAC Store | Secure auth & atomic JSON persistence | Specified / Implemented |

### B. Communication Architecture
As shown in Fig. 3, the communication architecture separates the farmer's React client, the standalone buyer portal, and backend AI/external services so API credentials remain exclusively on the server. The React frontend communicates over REST/JSON using signed bearer tokens and uploads browser-recorded audio or leaf images via multipart form requests. Verified buyers connect to `/buyer-portal` and exchange real-time offers and images over `/api/buyers/ws`.

![Fig. 3. Communication architecture for farmer, buyer, AI engines, and FastAPI core.](figures/fig3_communication_arch.png)  
*Fig. 3. Communication architecture for farmer, buyer, AI engines, and FastAPI core.*

### C. Software Architecture
The software architecture spans four layers (Table IV): a responsive React 19 presentation layer with trilingual `LanguageContext`; a FastAPI orchestration layer with Pydantic validation; local/cloud AI processing modules; and an atomic JSON persistence store.

**TABLE IV: Software layers and tools**

| Layer | Platform | Language / tool | Function |
| :--- | :--- | :--- | :--- |
| Frontend | Browser | React 19, Vite, Tailwind 4, Recharts | Dashboards, charts, `MediaRecorder` |
| Backend API | FastAPI | Python 3, Pydantic, HTTPX | Routing, scoring, auth, WebSockets |
| Local AI / ASR | CPU / Local GPU | Ollama, `faster-whisper`, PyAV | Local chat, VLM, ASR, UI translation |
| Buyer Desk | Browser | HTML5, CSS3, WebSocket | Real-time buyer chat & media |

### D. Conversational RAG and Multilingual Processing
The conversational workflow (`/api/chat`, Fig. 6) detects English, Hindi, or Marathi from explicit user preference, Devanagari lexical markers (including Marathi-specific `"ळ"`), or Romanized keywords (*kanda*, *gehu*, *kapus*, *tur*). Word-boundary alias matching retrieves structured records from the 55-crop catalog, 16-domain agricultural RAG base (`services/agri_rag.py`), and scheme summaries (PM-KISAN, PMFBY, KCC, PMKSY, SMAM, PM-KUSUM, e-NAM, PKVY, and Namo Shetkari Mahasanman Nidhi).

Verified live AGMARKNET price queries bypass generative models directly so LLMs cannot hallucinate commodity rates. Remaining queries cascade across four tiers:

$$\text{LLM}_{\text{chat}} = \text{Ollama} \rightarrow \text{Gemini} \rightarrow \text{HF (Qwen2.5-7B)} \rightarrow \text{Offline Engine} \quad (1)$$

Additionally, `POST /api/translation/ui` translates dynamic interface labels locally via Ollama while normalizing Devanagari digits back to ASCII `0–9`. Design calibration and gating parameters are summarized in Table V.

![Fig. 6. Flowchart for multilingual RAG retrieval and 4-tier LLM fallback.](figures/fig6_rag_chat_flow.png)  
*Fig. 6. Flowchart for multilingual RAG retrieval and 4-tier LLM fallback.*

**TABLE V: Parameters for design calibration and safety gating**

| Symbol | Description | Value |
| :--- | :--- | :--- |
| $c_{\text{img}}$ | Minimum vision diagnosis confidence | 0.70 (70%) |
| $c_{\text{txt}}$ | Minimum symptom-text confidence | 0.65 (65%) |
| $\text{sim}_{\min}$ | Minimum fuzzy label similarity | 0.52 |
| $E_{\min}$ | Minimum field factors for crop ranking | 2 factors |
| $w_e, w_b, w_l$ | Environmental, budget, and district weights | 0.7, 0.2, 0.1 |
| $B_{\text{audio}}$ | Max audio upload & decoding rate | 20 MB, 16 kHz |
| $N_{\text{iter}}$ | PBKDF2-SHA256 hashing iterations | 310,000 |

### E. Uncertainty-Aware Plant Disease Diagnosis
As illustrated in Fig. 7, `/api/disease/analyze` validates uploaded leaf images (up to 12 MB), downscales them to 1280×1280 px, and queries an installed Ollama vision model (default `llava:7b`) at $\tau = 0.1$ with candidate disease records. The vision model outputs `is_plant`, `plant_part`, `image_quality_status` ($q$), visual signs, and conservative confidence $c \in [0, 1]$:

$$\text{Status} = \begin{cases} \texttt{not\_plant}, & \text{if } \neg \texttt{is\_plant} \\ \texttt{uncertain}, & \text{if } c < 0.70 \text{ or } q \in \{\text{blurry, too\_dark, too\_far, unclear}\} \\ \texttt{identified}, & \text{otherwise, if } \text{sim}(\hat{y}, y_{\text{cat}}) \ge 0.52 \end{cases} \quad (2)$$

The VLM is strictly forbidden from prescribing pesticides or doses; treatments are fetched only from verified database entries with a mandatory KVK and pre-harvest interval (PHI) safety note. When Ollama vision is unavailable, `linkanjarad/mobilenet_v2_1.0_224-plant-disease-identification` serves as an optional Hugging Face fallback under the same 0.70 confidence threshold.

![Fig. 7. Flowchart for uncertainty-gated leaf disease diagnosis.](figures/fig7_disease_flow.png)  
*Fig. 7. Flowchart for uncertainty-gated leaf disease diagnosis.*

### F. Crop Recommendation and Plan-Linked Budgeting
The crop recommendation flow (`/api/crop/recommend`, Fig. 8) counts verified field inputs $E \in \{0, \dots, 5\}$ (season, water availability, soil texture, valid pH $\in [3.0, 10.5]$, and weather) and blocks ranking if $E < 2$. Compatible crops are scored on environmental fit $S_{\text{env}}$ (mean of season, water, soil, and pH distance penalty $\max(0, 100 - \lfloor 100 \cdot d_{\text{pH}} \rfloor)$) and ranked via:

$$S_{\text{rec}} = \text{round}\!\left(\frac{0.7 \, S_{\text{env}} + w_b \, S_{\text{bud}} + w_l \, S_{\text{loc}}}{0.7 + w_b + w_l}\right) \quad (3)$$

where $S_{\text{bud}}$ compares per-acre budget against Maharashtra 2018–19 Cost-C benchmarks ($1\text{ acre} = 0.404686\text{ ha}$) and $S_{\text{loc}}$ reflects 34-district Maharashtra production records. Only farmer-confirmed crop selections and allocated acres transfer to `BudgetOptimizerPage`, keeping AI alternatives strictly separate.

![Fig. 8. Flowchart for explainable crop recommendation and plan-linked budgeting.](figures/fig8_crop_budget_flow.png)  
*Fig. 8. Flowchart for explainable crop recommendation and plan-linked budgeting.*

### G. Weather, Market Intelligence, and Buyer Negotiation
Open-Meteo geocoding (`/api/weather`) ranks Indian village/district/state candidates by administrative hierarchy and returns current conditions plus a 7-day daily forecast. AGMARKNET integration (`/api/market/budget-reference`) queries live modal wholesale prices via `data.gov.in` with district-to-state fallback, while `/api/buyers/ws` powers real-time farmer–buyer chat and produce image sharing.

---

## VI. Implementation

### A. Prototype Platform
The prototype is built using React 19.2 (Vite 8.2, Tailwind CSS 4.3, Recharts 3.10) paired with FastAPI ($\ge 0.110$) and Python 3. Integration proceeded in modular stages: farmer authentication and profile persistence, live weather and 55-crop catalog APIs, 4-tier multilingual RAG and local `faster-whisper` voice ASR, uncertainty-gated disease screening, crop-to-budget plan transfer, and WebSocket buyer negotiation.

### B. Backend and Fallback Software
The FastAPI backend executes asynchronous HTTPX calls for Open-Meteo, AGMARKNET, Ollama, Gemini, and Hugging Face endpoints while offloading CPU-bound `faster-whisper` decoding to thread pools. If cloud API keys are absent or local Ollama is offline, the system degrades gracefully to its deterministic crop, disease, and scheme knowledge engine while clearly labeling missing live feeds instead of fabricating numbers.

### C. Infrastructure Cost
Because the core stack relies on open-source software (React, FastAPI, Ollama, `faster-whisper`, Open-Meteo public tier, and `data.gov.in` open API), software licensing cost is INR 0, allowing deployment on commodity developer hardware or low-cost VPS infrastructure with optional paid cloud escalation.

---

## VII. Tests and Results

### A. Test Conditions and Test Plan
The platform has been verified at the API and module level across all 10 routers, and a structured nine-scenario test plan (`T1`–`T9`, Table VI) is defined for controlled end-to-end evaluation across a representative Nashik farm profile (Sinnar, 6.4 acres, Black Cotton Soil, Kharif season) and field users.

**TABLE VI: Test scenarios planned**

| ID | Scenario | Purpose |
| :--- | :--- | :--- |
| T1 | Multilingual RAG Q&A | Accuracy and citation grounding in EN, HI, MR |
| T2 | Voice ASR transcription | `faster-whisper` vs. `whisper-1` latency & WER |
| T3 | 4-tier LLM fallback | Graceful degradation when Ollama/cloud offline |
| T4 | Low-quality leaf images | Abstention (`uncertain` / `not_plant`) verification |
| T5 | Symptom-text diagnosis | Alignment with catalog diseases (≥ 65% gate) |
| T6 | Crop recommendation | $E < 2$ warning gate & factor scoring audit |
| T7 | Plan-linked budget | Only farmer-confirmed acres transfer to Cost-C |
| T8 | Weather & AGMARKNET | Live geocoding accuracy & mandi fallback |
| T9 | WebSocket buyer chat | Real-time message and image delivery at `/ws` |

---

## VIII. Discussion
The proposed architecture trades unconstrained generative fluency for epistemic safety, privacy, and offline resilience. Local inference via Ollama and quantized `faster-whisper` eliminates external data leakage for farmer profiles and UI translation, but introduces CPU/RAM latency on modest hardware. Vision-based leaf diagnosis remains sensitive to field illumination and camera focus [3]; hence, conservative thresholds ($c \ge 0.70$) and decoupling treatment lookup from LLM generation prevent dangerous pesticide hallucinations. Similarly, separating historical 2018–19 Cost-C benchmarks from live AGMARKNET supplier quotes ensures financial transparency.

---

## IX. Future Scope
Future extensions include: (i) conducting field usability and word-error-rate (WER) trials with farmers across Maharashtra in Marathi, Hindi, and English; (ii) replacing benchmark market-timing curves with live Chronos-based time-series forecasting trained on multi-year AGMARKNET arrivals; (iii) fusing IoT soil moisture and NPK sensor telemetry into the Crop Intelligence scoring module; and (iv) deploying a dedicated offline-first mobile client under the `mobile-app` workspace.

---

## X. Conclusion
This paper presented the design and implementation of **AgroTech AI**, an intelligent conversational assistant for precision farming integrating trilingual RAG chat, local/cloud voice transcription, uncertainty-gated leaf disease diagnosis, explainable multi-factor crop recommendation, plan-linked Cost-C budgeting, Open-Meteo weather forecasts, AGMARKNET mandi pricing, and a WebSocket buyer negotiation desk. By pairing local-first open-source execution with strict abstention thresholds and deterministic fallbacks, the platform delivers transparent, reliable agricultural decision support, with comprehensive field trial metrics scheduled under the proposed `T1`–`T9` test plan.

---

## References
[1] D. P. Hughes and M. Salathé, "An open access repository of images on plant health to enable the development of mobile disease diagnostics," *arXiv preprint arXiv:1511.08060*, 2015.  
[2] S. P. Mohanty, D. P. Hughes, and M. Salathé, "Using deep learning for image-based plant disease detection," *Frontiers in Plant Science*, vol. 7, p. 1419, 2016.  
[3] M. Sandler, A. Howard, M. Zhu, A. Zhmoginov, and L.-C. Chen, "MobileNetV2: Inverted residuals and linear bottlenecks," in *Proc. IEEE/CVF Conf. Comput. Vis. Pattern Recognit. (CVPR)*, 2018, pp. 4510–4520.  
[4] P. Lewis *et al.*, "Retrieval-augmented generation for knowledge-intensive NLP tasks," in *Adv. Neural Inf. Process. Syst. (NeurIPS)*, vol. 33, 2020, pp. 9459–9474.  
[5] A. Radford, J. W. Kim, T. Xu, G. Brockman, C. McLeavey, and I. Sutskever, "Robust speech recognition via large-scale weak supervision," in *Proc. Int. Conf. Mach. Learn. (ICML)*, 2023, pp. 28492–28518.  
[6] H. Liu, C. Li, Q. Wu, and Y. J. Lee, "Visual instruction tuning," in *Adv. Neural Inf. Process. Syst. (NeurIPS)*, vol. 36, 2023.  
[7] A. Tzachor, M. Devare, B. King, S. Avin, and S. Ó hÉigeartaigh, "Large language models and agricultural extension services," *Nature Food*, vol. 4, pp. 941–948, 2023.  
[8] S. Pudumalar, E. Ramanujam, R. H. Rajashree, C. Kavya, T. Kiruthika, and J. Nisha, "Crop recommendation system for precision agriculture," in *Proc. 8th Int. Conf. Adv. Comput. (ICoAC)*, 2017, pp. 32–36.  
[9] Indian Council of Agricultural Research (ICAR), "State-specific agricultural advisories and crop management context," Ministry of Agriculture & Farmers Welfare, Govt. of India, 2022. [Online]. Available: https://icar.gov.in  
[10] Directorate of Economics and Statistics (DES), "Report on farm activities and Cost-C cultivation benchmarks (2018–19)," Government of Maharashtra, 2019. [Online]. Available: https://mahades.maharashtra.gov.in  
