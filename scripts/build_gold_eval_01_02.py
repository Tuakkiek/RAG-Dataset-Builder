"""Build and validate the Pro Max Gold Standard Evaluation dataset for Books (01) and Textbooks (02).

Outputs:
    - data/evaluation/gold/01_sach.jsonl (18 items: GOLD-01-001 .. GOLD-01-018)
    - data/evaluation/gold/02_giao-trinh.jsonl (12 items: GOLD-02-001 .. GOLD-02-012)
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHUNKS_PATH = ROOT / "data" / "chunked" / "chunks.jsonl"
OUT_DIR = ROOT / "data" / "evaluation" / "gold"

REQUIRED_FIELDS = (
    "id",
    "doc_id",
    "chunk_id",
    "parent_id",
    "relevant_chunk_ids",
    "document_title",
    "section_path",
    "question",
    "query_variants",
    "key_points",
    "answer",
    "evidence",
    "evidence_clean",
    "must_not_claim",
    "page",
    "question_type",
    "reasoning_type",
    "difficulty",
    "language",
    "source_file",
)

ALLOWED_TYPES = {
    "Định nghĩa, khái niệm",
    "Nguyên lý hoạt động",
    "So sánh các phương pháp",
    "Giải thích công thức, thuật toán",
    "Vận dụng kiến thức",
}

ALLOWED_REASONING_TYPES = {
    "conceptual_taxonomy",
    "causal_mechanism",
    "method_comparison",
    "formula_interpretation",
    "algorithm_steps",
    "practical_application",
}

ALLOWED_DIFFICULTIES = {"easy", "medium", "hard"}
ALLOWED_LANGUAGES = {"vi", "en"}


GOLD_01: list[dict] = [
    {
        "id": "GOLD-01-001",
        "doc_id": "EN_BK_001_AI_Agents_in_Depth",
        "chunk_id": "EN_BK_001_AI_Agents_in_Depth_C000040",
        "relevant_chunk_ids": ["EN_BK_001_AI_Agents_in_Depth_C000040"],
        "document_title": "AI Agents in Depth: Design Principles and Engineering Practice",
        "question": "How are the five AI application engineering paradigms—Prompt, Context, Harness, Loop, and Graph Engineering—defined and nested?",
        "query_variants": [
            "What distinguishes Prompt, Context, Harness, Loop, and Graph Engineering in AI agent development?",
            "How does engineering scope expand across successive waves from instruction tuning to stateful multi-step orchestration?"
        ],
        "key_points": [
            "Prompt Engineering refines natural-language instructions fed to the model",
            "Context Engineering systematically manages all visible inputs including system instructions, tools, history, and external knowledge",
            "Harness Engineering covers external infrastructure such as constraints, verification, feedback loops, and error recovery",
            "Loop Engineering governs sustained autonomous execution across runs, while Graph Engineering orchestrates agent loops, deterministic code, and human approvals as an explicit stateful execution graph",
            "The earlier paradigms form nested layers (Prompt ⊂ Context ⊂ Harness ⊂ Loop) rather than replacements"
        ],
        "answer": (
            "The five paradigms form a nested progression that widens the engineer's scope outside the model: "
            "(1) Prompt Engineering refines natural-language instructions; "
            "(2) Context Engineering systematically manages everything the model sees (system prompts, tool definitions, conversation history, external knowledge); "
            "(3) Harness Engineering builds the surrounding execution infrastructure (constraints, verification methods, feedback loops, error recovery); "
            "(4) Loop Engineering extends control from a single run to sustained autonomous operation across runs (deciding what to do next, when to verify, and when a task is done); and "
            "(5) Graph Engineering orchestrates agent loops, deterministic programs, and human approvals into an explicit execution graph with capability nodes, routing edges, and persisted structured state. "
            "Each stage encapsulates the previous one (Prompt ⊂ Context ⊂ Harness ⊂ Loop) rather than replacing it."
        ),
        "evidence": (
            "These five stages are not replacements but nested layers: Prompt Engineering is a subset of Context Engineering, "
            "which is a subset of Harness Engineering, which is a subset of Loop Engineering. Each layer widens the engineer’s "
            "scope of concern and influence beyond the last."
        ),
        "evidence_clean": (
            "These five stages are not replacements but nested layers: Prompt Engineering is a subset of Context Engineering, "
            "which is a subset of Harness Engineering, which is a subset of Loop Engineering. Each layer widens the engineer's "
            "scope of concern and influence beyond the last."
        ),
        "must_not_claim": [
            "Do not claim that Loop Engineering or Context Engineering replaces Prompt Engineering as mutually exclusive alternatives.",
            "Do not claim that Graph Engineering modifies model weights or pre-training objectives."
        ],
        "page": 33,
        "question_type": "Định nghĩa, khái niệm",
        "reasoning_type": "conceptual_taxonomy",
        "difficulty": "medium",
        "language": "en",
        "source_file": "data/01_raw/01_sach/en/EN_BK_001_AI Agents in Depth.pdf",
    },
    {
        "id": "GOLD-01-002",
        "doc_id": "EN_BK_005_AI_Technology_Huawei",
        "chunk_id": "EN_BK_005_AI_Technology_Huawei_C000160",
        "relevant_chunk_ids": [
            "EN_BK_005_AI_Technology_Huawei_C000160",
            "EN_BK_005_AI_Technology_Huawei_C000161"
        ],
        "document_title": "Artificial Intelligence Technology (Huawei)",
        "question": "In the backpropagation algorithm, how do parameter deviations across layers relate to the output loss function, and why is ∂J/∂o crucial?",
        "query_variants": [
            "Explain how layer-wise errors accumulate to form the loss function and enable backpropagation.",
            "Why is the sensitivity of the loss with respect to the final network output central to training deep multi-layer models?"
        ],
        "key_points": [
            "Non-minimal loss J(w) results from deviations between current parameters w and their optimal values across all L layers",
            "During forward propagation, each layer introduces an error that accumulates layer by layer and manifests in the output-layer loss",
            "Without an explicit closed-form model function, the direct relationship between J and intermediate parameters is unknown, whereas ∂J/∂o (loss with respect to model output) is explicit",
            "Expanding the loss with the penultimate output o' and output activation f yields J(w) = (1/(2m)) Σ (t_d - f(w_L o'_d))^2"
        ],
        "answer": (
            "During training iterations, the loss J(w) is not at its minimum because the parameters in each of the L layers deviate from their optimal values. "
            "During forward propagation, each layer contributes a certain error; these errors accumulate layer by layer and ultimately appear as the loss function at the output layer. "
            "When no explicit global model function is given, the direct relationship between the loss J and deep parameters is not immediately obvious, "
            "but the derivative of the loss with respect to the model output, ∂J/∂o, is evident. Writing the output via the penultimate layer output o' and output activation f as "
            "J(w) = (1/(2m)) Σ (t_d - f(w_L o'_d))^2 exposes this link and provides the foundation for propagating error signals backward."
        ),
        "evidence": (
            "During the forward propagation process, each layer will cause a certain error. As these errors accumulating layer by layer, "
            "they are eventually manifested in the form of a loss function in the output layer. When there is no given model function, "
            "we cannot be sure about the relationship between a loss function and the parameters. However, the relationship between "
            "the loss function and the model output $\\partial J / \\partial o$ is evident. This is the key to understand the backpropagation algorithm."
        ),
        "evidence_clean": (
            "During the forward propagation process, each layer causes a certain error. As these errors accumulate layer by layer, "
            "they are eventually manifested in the loss function at the output layer. When there is no given closed-form model function, "
            "the direct relationship between the loss function and intermediate parameters is unclear, whereas the relationship between "
            "the loss function and the model output ∂J/∂o is evident—which is the key to understanding backpropagation."
        ),
        "must_not_claim": [
            "Do not claim that L includes the input layer when counting parameterized layers in this formulation.",
            "Do not claim that backpropagation directly solves a closed-form equation without iterative parameter updates."
        ],
        "page": 110,
        "question_type": "Nguyên lý hoạt động",
        "reasoning_type": "causal_mechanism",
        "difficulty": "medium",
        "language": "en",
        "source_file": "data/01_raw/01_sach/en/EN_BK_005_AI Technology Huawei.pdf",
    },
    {
        "id": "GOLD-01-003",
        "doc_id": "EN_BK_011_Computer_Vision_Models_Learning",
        "chunk_id": "EN_BK_011_Computer_Vision_Models_Learning_C000039",
        "relevant_chunk_ids": ["EN_BK_011_Computer_Vision_Models_Learning_C000039"],
        "document_title": "Computer Vision: Models, Learning, and Inference",
        "question": "What are the parameters and probability density formula of the univariate normal distribution, and how is it used in computer vision?",
        "query_variants": [
            "Explain the roles of mean and variance in the univariate Gaussian density function and its vision applications.",
            "How are continuous bell-curve distributions parameterized and applied to pixel intensity and object distance?"
        ],
        "key_points": [
            "Defined over continuous real values x ∈ [-∞, ∞] using formula Pr(x) = (1/√(2πσ²)) exp[-0.5(x - μ)² / σ²]",
            "Mean μ can take any real value and determines the position of the distribution peak",
            "Variance σ² takes only positive values and determines the width (spread) of the distribution",
            "In computer vision, it models pixel intensities (ignoring quantization) and world-state quantities such as object distance"
        ],
        "answer": (
            "The univariate normal (Gaussian) distribution is defined on continuous values x ∈ [-∞, ∞] by "
            "Pr(x) = (1 / √(2πσ²)) exp[-0.5 (x - μ)² / σ²], abbreviated as Norm_x[μ, σ²]. "
            "It has two parameters: the mean μ (any real value), which sets the peak position, and the variance σ² (strictly positive), which controls the width of the distribution. "
            "In computer vision, it is commonly used to model continuous pixel intensities (treating quantized values as continuous) as well as world states like distance to an object."
        ),
        "evidence": (
            "The normal distribution has two parameters, the mean $\\mu$ and the variance $\\sigma ^ { 2 }$ The parameter $\\mu$ can take any value and determines the position of the peak. "
            "The parameter $\\sigma ^ { 2 }$ takes only positive values and determines the width of the distribution. The normal distribution is defined as\n\n"
            "\\[\nP r (x) = \\frac {1}{\\sqrt {2 \\pi \\sigma^ {2}}} \\exp \\left[ - 0. 5 (x - \\mu) ^ {2} / \\sigma^ {2} \\right],\\tag{3.11}\n\\]"
        ),
        "evidence_clean": (
            "The normal distribution has two parameters: the mean μ (any real value, determining peak position) and the variance σ² "
            "(strictly positive, determining distribution width), defined as Pr(x) = (1 / √(2πσ²)) exp[-0.5 (x - μ)² / σ²]."
        ),
        "must_not_claim": [
            "Do not claim that the variance σ² can take zero or negative values.",
            "Do not claim that pixel intensities are inherently continuous without noting the approximation of ignoring quantization."
        ],
        "page": 42,
        "question_type": "Giải thích công thức, thuật toán",
        "reasoning_type": "formula_interpretation",
        "difficulty": "easy",
        "language": "en",
        "source_file": "data/01_raw/01_sach/en/EN_BK_011_Computer Vision Models Learning.pdf",
    },
    {
        "id": "GOLD-01-004",
        "doc_id": "EN_BK_021_Intro_to_Deep_Learning_MIT",
        "chunk_id": "EN_BK_021_Intro_to_Deep_Learning_MIT_C000122",
        "relevant_chunk_ids": ["EN_BK_021_Intro_to_Deep_Learning_MIT_C000122"],
        "document_title": "Introduction to Machine Learning with Python",
        "question": "When should you apply k-Nearest Neighbors (k-NN) as a baseline, and under what dataset conditions does it perform poorly in practice?",
        "query_variants": [
            "What are the practical strengths, key hyperparameters, and limitations of the k-NN classifier?",
            "Why do instance-based neighbor methods struggle on high-dimensional sparse inputs and large sample counts at inference time?"
        ],
        "key_points": [
            "Key parameters are the number of neighbors (small values like 3 or 5 often work well) and the distance metric (Euclidean by default)",
            "Strengths: very easy to understand, fast to build the model, and provides a strong baseline without heavy tuning",
            "Weaknesses: prediction becomes slow on very large training sets (many samples or features), requires data preprocessing, and performs poorly on high-dimensional (hundreds+ features) or sparse datasets"
        ],
        "answer": (
            "k-NN is ideal as an initial baseline model because it is simple to interpret, fast to construct, and often achieves reasonable accuracy with minimal tuning "
            "(using Euclidean distance and a small number of neighbors such as 3 or 5). However, you should avoid relying on k-NN in production when the training set has many samples or features, "
            "because prediction becomes slow; it also requires preprocessing and degrades severely on high-dimensional datasets (hundreds or more features) and sparse datasets where most features are zero."
        ),
        "evidence": (
            "One of the strengths of k-NN is that the model is very easy to understand, and often gives reasonable performance without a lot of adjustments. "
            "Using this algorithm is a good baseline method to try before considering more advanced techniques. Building the nearest neighbors model is usually very fast, "
            "but when your training set is very large (either in number of features or in number of samples) prediction can be slow. "
            "When using the k-NN algorithm, it’s important to preprocess your data (see Chap ter 3). This approach often does not perform well on datasets with many features "
            "(hundreds or more), and it does particularly badly with datasets where most features are 0 most of the time (so-called sparse datasets)."
        ),
        "evidence_clean": (
            "k-NN is easy to understand, fast to build, and gives reasonable baseline performance without extensive tuning. "
            "However, prediction can be slow when the training set is very large (many samples or features), preprocessing is important, "
            "and it performs poorly on datasets with hundreds or more features or sparse datasets where most entries are zero."
        ),
        "must_not_claim": [
            "Do not claim that building (fitting) the k-NN model is the slow bottleneck rather than prediction time.",
            "Do not claim that k-NN performs well out of the box on sparse high-dimensional datasets without preprocessing."
        ],
        "page": 58,
        "question_type": "Vận dụng kiến thức",
        "reasoning_type": "practical_application",
        "difficulty": "medium",
        "language": "en",
        "source_file": "data/01_raw/01_sach/en/EN_BK_021_Intro to Deep Learning MIT.pdf",
    },
    {
        "id": "GOLD-01-005",
        "doc_id": "EN_BK_022_Intro_to_ML_Foundations",
        "chunk_id": "EN_BK_022_Intro_to_ML_Foundations_C000013",
        "relevant_chunk_ids": [
            "EN_BK_022_Intro_to_ML_Foundations_C000012",
            "EN_BK_022_Intro_to_ML_Foundations_C000013"
        ],
        "document_title": "Mitigating Bias in Artificial Intelligence: An Equity Fluent Leadership Playbook",
        "question": "Through what mechanisms does bias enter AI training datasets during data generation, collection, and preparation?",
        "query_variants": [
            "Why are AI training datasets often biased even when they appear to reflect real-world activity?",
            "How do underrepresentation gaps, subjective labeling, and historical records introduce inequity into machine learning inputs?"
        ],
        "key_points": [
            "Data gaps occur when certain communities have little or no representation in generated and collected records",
            "Existing datasets embed historical racial, economic, and gender biases because historical data preserves past inequities",
            "Human choices directly shape what, where, and how data is collected, categorized, and parameterized",
            "Subjective human labeling further injects bias into training datasets"
        ],
        "answer": (
            "Bias enters AI training datasets at multiple stages rather than solely from algorithms: "
            "(1) during data generation and collection, significant coverage gaps leave some communities underrepresented while recorded data reflects existing racial, economic, and gender disparities; "
            "(2) humans make subjective decisions about what, where, and how data is collected, categorized, and structured into dataset parameters; "
            "(3) data labeling is itself subjective; and "
            "(4) historical datasets preserve and reproduce biases from the past."
        ),
        "evidence": (
            "Data is assumed to accurately reflect the world, but there are significant data gaps (including little or no data coming from particular communities<sup>10</sup>) "
            "and data is rife with racial, economic and gender biases.<sup>11</sup> In addition, human influence cannot be eliminated from data. "
            "In many cases, humans decide what, where and how data is collected and categorized, as well as parameters for a **dataset**. "
            "Data is also **labeled**, which can be subjective. Data collected in the past preserves and reflects that past.<sup>12</sup>"
        ),
        "evidence_clean": (
            "Data is assumed to accurately reflect the world, but there are significant data gaps (little or no data from particular communities) "
            "and racial, economic, and gender biases. Human influence cannot be eliminated: humans decide what, where, and how data is collected, "
            "categorized, and parameterized; labeling can be subjective; and historical data preserves and reflects the past."
        ),
        "must_not_claim": [
            "Do not claim that raw collected data is neutral or free from human influence.",
            "Do not claim that bias enters AI systems exclusively through model architecture rather than training data."
        ],
        "page": 11,
        "question_type": "Nguyên lý hoạt động",
        "reasoning_type": "causal_mechanism",
        "difficulty": "easy",
        "language": "en",
        "source_file": "data/01_raw/01_sach/en/EN_BK_022_Intro to ML Foundations.pdf",
    },
    {
        "id": "GOLD-01-006",
        "doc_id": "EN_BK_025_Neural_Networks_and_Deep_Learning",
        "chunk_id": "EN_BK_025_Neural_Networks_and_Deep_Learning_C000162",
        "relevant_chunk_ids": [
            "EN_BK_025_Neural_Networks_and_Deep_Learning_C000161",
            "EN_BK_025_Neural_Networks_and_Deep_Learning_C000162"
        ],
        "document_title": "Neural Networks and Deep Learning (Michael Nielsen)",
        "question": "How do the weight-update rules of L1 and L2 regularization differ in how they shrink weights of small versus large magnitudes?",
        "query_variants": [
            "Compare L1 vs L2 regularization weight shrinkage formulas and explain why L1 produces sparser neural networks.",
            "Contrast constant-step weight decay versus proportional weight decay for small and large parameters."
        ],
        "key_points": [
            "L1 update rule shrinks weights by a constant step (ηλ/n)·sgn(w) toward zero, whereas L2 scales weights multiplicatively by (1 - ηλ/n)",
            "For large |w|, L1 shrinks the weight much less than L2 because the L1 shrinkage is constant while L2 shrinkage is proportional to w",
            "For small |w|, L1 shrinks the weight much more strongly than L2",
            "Consequently, L1 concentrates weight in a small set of high-importance connections while driving other weights toward zero"
        ],
        "answer": (
            "Both L1 and L2 regularization shrink weights to penalize large magnitudes, but their update rules behave differently: "
            "L1 updates weights via w' = w - (ηλ/n)·sgn(w) - η(∂C₀/∂w), subtracting a constant amount toward 0, whereas L2 uses w' = w(1 - ηλ/n) - η(∂C₀/∂w), shrinking weights proportionally to |w|. "
            "Therefore, when |w| is large, L1 shrinks the weight far less than L2; when |w| is small, L1 shrinks it much more than L2. "
            "As a result, L1 regularization concentrates the network's weights on a small number of important connections and drives the rest toward zero."
        ),
        "evidence": (
            "In L1 regularization, the weights shrink by a constant amount toward 0. In L2 regularization, the weights shrink by an amount which is proportional to** w**. "
            "And so when a particular weight has a large magnitude, |**w**|, L1 regularization shrinks the weight much less than L2 regularization does. "
            "By contrast, when |**w**| is small, L1 regularization shrinks the weight much more than L2 regularization. "
            "The net result is that L1 regularization tends to concentrate the weight of the network in a relatively small number of high-importance connections, while the other weights are driven toward zero.**"
        ),
        "evidence_clean": (
            "In L1 regularization, weights shrink by a constant amount toward 0, whereas in L2 regularization, weights shrink by an amount proportional to w. "
            "When |w| is large, L1 shrinks the weight much less than L2; when |w| is small, L1 shrinks it much more than L2, "
            "concentrating network weights in a small number of high-importance connections while driving other weights toward zero."
        ),
        "must_not_claim": [
            "Do not claim that L1 regularization shrinks large weights more strongly than L2 regularization.",
            "Do not claim that L2 regularization drives small weights to zero faster than L1."
        ],
        "page": 96,
        "question_type": "So sánh các phương pháp",
        "reasoning_type": "method_comparison",
        "difficulty": "hard",
        "language": "en",
        "source_file": "data/01_raw/01_sach/en/EN_BK_025_Neural Networks and Deep Learning.pdf",
    },
    {
        "id": "GOLD-01-007",
        "doc_id": "EN_BK_029_Speech_and_Language_Processing",
        "chunk_id": "EN_BK_029_Speech_and_Language_Processing_C000107",
        "relevant_chunk_ids": [
            "EN_BK_029_Speech_and_Language_Processing_C000105",
            "EN_BK_029_Speech_and_Language_Processing_C000107"
        ],
        "document_title": "Speech and Language Processing (Jurafsky & Martin)",
        "question": "Explain the dynamic programming recurrence for Levenshtein minimum edit distance D[i, j] when insertion/deletion cost 1 and substitution costs 2.",
        "query_variants": [
            "How is the dynamic programming table updated in Levenshtein edit distance when replacing a mismatched character costs as much as deleting plus inserting?",
            "Write and explain the three-branch recurrence for D[i, j] in minimum edit distance."
        ],
        "key_points": [
            "Insertion and deletion each have cost 1, corresponding to D[i - 1, j] + 1 and D[i, j - 1] + 1",
            "Substitution has cost 2 when source[i] ≠ target[j] (equivalent to one insertion plus one deletion) and cost 0 when source[i] = target[j]",
            "D[i, j] takes the minimum over the three transitions: D[i - 1, j] + 1, D[i, j - 1] + 1, and D[i - 1, j - 1] + (2 if source[i] ≠ target[j] else 0)"
        ],
        "answer": (
            "In the version of Levenshtein distance where insertions and deletions each cost 1 and non-identical substitutions cost 2 (identical characters cost 0), "
            "the dynamic programming cell D[i, j] is computed as the minimum of three transitions: "
            "D[i - 1, j] + 1 (deletion from source), D[i, j - 1] + 1 (insertion into target), and "
            "D[i - 1, j - 1] + (2 if source[i] ≠ target[j], or 0 if source[i] = target[j])."
        ),
        "evidence": (
            "Under this version of Levenshtein, the computation for $D [ i , j ]$ becomes:\n\n"
            "\\[\nD [ i, j ] = \\min \\left\\{ \\begin{array}{l} D [ i - 1, j ] + 1 \\\\ D [ i, j - 1 ] + 1 \\\\ D [ i - 1, j - 1 ] + \\left\\{ \\begin{array}{l l} 2; & \\text {if source[i]\\neq target[j]} \\\\ 0; & \\text {if source[i]=target[j]} \\end{array} \\right. \\end{array} \\right.\\tag{2.20}\n\\]"
        ),
        "evidence_clean": (
            "With insertion and deletion costs equal to 1 and mismatch substitution cost equal to 2 (0 if characters match), "
            "D[i, j] = min(D[i - 1, j] + 1, D[i, j - 1] + 1, D[i - 1, j - 1] + (2 if source[i] != target[j] else 0))."
        ),
        "must_not_claim": [
            "Do not claim that substituting two identical characters incurs cost 2.",
            "Do not claim that substitution always costs 1 in this specific Eq. 2.20 formulation."
        ],
        "page": 70,
        "question_type": "Giải thích công thức, thuật toán",
        "reasoning_type": "formula_interpretation",
        "difficulty": "hard",
        "language": "en",
        "source_file": "data/01_raw/01_sach/en/EN_BK_029_Speech and Language Processing.pdf",
    },
    {
        "id": "GOLD-01-008",
        "doc_id": "EN_BK_031_The_Little_Book_of_Deep_Learning",
        "chunk_id": "EN_BK_031_The_Little_Book_of_Deep_Learning_C000057",
        "relevant_chunk_ids": ["EN_BK_031_The_Little_Book_of_Deep_Learning_C000057"],
        "document_title": "The Little Book of Deep Learning (François Fleuret)",
        "question": "What is a token embedding layer, what hyperparameters and trainable matrix define it, and how does it transform an input integer tensor?",
        "query_variants": [
            "Define a token embedding layer including its vocabulary hyperparameter, vector dimension, and tensor shape transformation.",
            "How does a neural lookup table convert discrete integer indices into real-valued vector representations?"
        ],
        "key_points": [
            "An embedding layer is a lookup table that directly maps discrete integer tokens to vectors",
            "It is defined by two hyperparameters—vocabulary size N (number of token values) and embedding dimension D—and one trainable N × D weight matrix M",
            "Given an integer tensor X of shape D₁ × ⋯ × D_K with values in {0, ..., N - 1}, it outputs a real-valued tensor Y of shape D₁ × ⋯ × D_K × D via Y[d₁, ..., d_K] = M[X[d₁, ..., d_K]]"
        ],
        "answer": (
            "A token embedding layer is a lookup table that maps discrete token indices directly to continuous vectors. "
            "It is specified by two hyperparameters—N (the number of possible token values) and D (the output vector dimension)—along with a single trainable weight matrix M of size N × D. "
            "Given an input integer tensor X of shape D₁ × ⋯ × D_K containing values in {0, ..., N - 1}, the layer returns a real-valued tensor Y of shape D₁ × ⋯ × D_K × D "
            "defined elementwise by looking up rows of M: Y[d₁, ..., d_K] = M[X[d₁, ..., d_K]]."
        ),
        "evidence": (
            "Such a layer is defined by two <u>hyper-parame</u>ters: the number N of possible token values, and the dimension D of the output vectors, and one trainable $N \\times D$ weight matrix M.\n\n"
            "Given as input an integer tensor X of dimension $D _ { 1 } \\times \\cdots \\times D _ { K }$ and values in $\\{ 0 , \\ldots , N   -   1 \\}$ such a layer returns a real-valued tensor Y of dimension $D _ { 1 } \\mathop { \\times  \\cdot  \\cdot  \\times } D _ { K } \\mathop { \\times  } D$ with"
        ),
        "evidence_clean": (
            "An embedding layer is a lookup table defined by two hyperparameters—N (number of possible token values) and D (output vector dimension)—"
            "and one trainable N × D weight matrix M. Given an integer tensor X of dimension D₁ × ⋯ × D_K with values in {0, ..., N - 1}, "
            "it returns a real-valued tensor Y of dimension D₁ × ⋯ × D_K × D via Y[d₁, ..., d_K] = M[X[d₁, ..., d_K]]."
        ),
        "must_not_claim": [
            "Do not claim that the embedding matrix M is fixed/non-trainable.",
            "Do not claim that the output tensor loses the spatial/sequence dimensions D₁ × ⋯ × D_K of the input tensor X."
        ],
        "page": 98,
        "question_type": "Định nghĩa, khái niệm",
        "reasoning_type": "conceptual_taxonomy",
        "difficulty": "easy",
        "language": "en",
        "source_file": "data/01_raw/01_sach/en/EN_BK_031_The Little Book of Deep Learning.pdf",
    },
    {
        "id": "GOLD-01-009",
        "doc_id": "EN_BK_032_Understanding_Deep_Learning",
        "chunk_id": "EN_BK_032_Understanding_Deep_Learning_C000076",
        "relevant_chunk_ids": [
            "EN_BK_032_Understanding_Deep_Learning_C000075",
            "EN_BK_032_Understanding_Deep_Learning_C000076"
        ],
        "document_title": "Understanding Deep Learning (Simon J.D. Prince)",
        "question": "Why does composing two shallow ReLU networks create more linear regions than a single shallow network with the same total hidden units?",
        "query_variants": [
            "Explain the 'folding' mechanism by which deep ReLU networks multiply the number of linear regions.",
            "Why does stacking hidden layers yield multiplicative piecewise linear expressivity instead of merely additive regions?"
        ],
        "key_points": [
            "With ReLU activations, a composed deep network still defines a piecewise linear function",
            "The first network maps multiple distinct input ranges (e.g., three alternating positive/negative slope regions) onto the same output interval y ∈ [-1, 1]",
            "This effectively 'folds' the input space back onto itself so multiple inputs share the same intermediate output",
            "The second network's function (e.g., 3 regions) is then replicated across every folded branch, multiplying linear regions (3 × 3 = 9 instead of 6)"
        ],
        "answer": (
            "Composing two 3-hidden-unit ReLU networks yields a piecewise linear function that can generate more linear regions than a shallow network with six hidden units. "
            "Specifically, if the first network produces alternating positive and negative slopes that map three separate ranges of x onto the same output interval y ∈ [-1, 1], "
            "it effectively 'folds' the input space x back onto itself so multiple distinct inputs produce identical y values. "
            "When the second network applies its mapping over y ∈ [-1, 1], that function is duplicated across every folded segment—creating 9 linear regions from two 3-unit layers."
        ),
        "evidence": (
            "A different way to think about composing networks is that the first network “folds” the input space $x$ back onto itself so that multiple inputs generate the same output. "
            "Then the second network applies a function, which is replicated at all points that were folded on top of one another (figure 4.3)."
        ),
        "evidence_clean": (
            "Composing networks works because the first network folds the input space x back onto itself so that multiple distinct inputs generate the same intermediate output; "
            "the second network then applies a function that is replicated across all folded regions."
        ),
        "must_not_claim": [
            "Do not claim that ReLU composition produces smooth non-piecewise-linear functions.",
            "Do not claim that a shallow network with 6 units always produces more linear regions than two composed 3-unit layers."
        ],
        "page": 57,
        "question_type": "Nguyên lý hoạt động",
        "reasoning_type": "causal_mechanism",
        "difficulty": "hard",
        "language": "en",
        "source_file": "data/01_raw/01_sach/en/EN_BK_032_Understanding Deep Learning.pdf",
    },
    {
        "id": "GOLD-01-010",
        "doc_id": "VI_BK_001_AI_Agents_in_Depth_Tieng_Viet",
        "chunk_id": "VI_BK_001_AI_Agents_in_Depth_Tieng_Viet_C000064",
        "relevant_chunk_ids": [
            "VI_BK_001_AI_Agents_in_Depth_Tieng_Viet_C000063",
            "VI_BK_001_AI_Agents_in_Depth_Tieng_Viet_C000064"
        ],
        "document_title": "Hiểu sâu về AI Agent: Nguyên lý thiết kế và thực hành kỹ thuật",
        "question": "Ba cơ chế học tập của AI Agent (học trong ngữ cảnh, học từ sản phẩm bên ngoài và hậu huấn luyện tham số) phối hợp với nhau như thế nào?",
        "query_variants": [
            "So sánh vai trò của In-Context Learning, học từ bên ngoài và hậu huấn luyện (post-training) đối với AI Agent.",
            "Khi nào hệ thống tác tử cần cập nhật trọng số mô hình thay vì chỉ thích nghi tại chỗ qua ngữ cảnh hoặc kho tri thức ngoài?"
        ],
        "key_points": [
            "Ba cơ chế không loại trừ lẫn nhau mà phối hợp trên các thang thời gian khác nhau",
            "Ngữ cảnh (In-Context Learning) đảm nhiệm thích nghi tức thời tại chỗ",
            "Sản phẩm bên ngoài (External Learning) giúp tích lũy tri thức có kiểm soát",
            "Hậu huấn luyện (post-training) cập nhật tham số mô hình với chi phí triển khai cao hơn nhưng nội hóa các năng lực nhiều chiều khó diễn đạt bằng quy tắc (ảnh y khoa, phong cách ngôn ngữ, chiến lược hàm ẩn) và cho khả năng khái quát rộng"
        ],
        "answer": (
            "Ba cơ chế học tập của AI Agent không loại trừ lẫn nhau mà phối hợp bổ trợ trên những thang thời gian khác nhau: "
            "(1) Học trong ngữ cảnh (In-Context Learning) xử lý việc thích nghi linh hoạt ngay tại chỗ; "
            "(2) Học từ bên ngoài (External Learning) tích lũy kinh nghiệm và tri thức thành các sản phẩm bên ngoài có kiểm soát; "
            "(3) Hậu huấn luyện (post-training) trực tiếp cập nhật tham số mô hình—tuy có chi phí triển khai cao hơn nhưng tạo ra khả năng khái quát tự nhiên và rộng, "
            "cần thiết cho các năng lực nhiều chiều khó biểu đạt tường minh bằng quy tắc như đọc ảnh y khoa, phong cách ngôn ngữ tự nhiên hay chiến lược quyết định hàm ẩn."
        ),
        "evidence": (
            "Vậy nên ba con đường này không phải là những phân loại loại trừ lẫn nhau, mà là các cơ chế phối hợp trên những thang thời gian khác nhau: "
            "ngữ cảnh lo thích nghi tại chỗ, sản phẩm bên ngoài lo tích lũy có kiểm soát, tham số lo nội hóa những năng lực khó biểu đạt tường minh."
        ),
        "evidence_clean": (
            "Ba con đường này không loại trừ lẫn nhau mà là các cơ chế phối hợp trên những thang thời gian khác nhau: "
            "ngữ cảnh lo thích nghi tại chỗ, sản phẩm bên ngoài lo tích lũy có kiểm soát, còn cập nhật tham số lo nội hóa những năng lực khó biểu đạt tường minh."
        ),
        "must_not_claim": [
            "Không khẳng định ba cơ chế học tập này loại trừ lẫn nhau.",
            "Không khẳng định cập nhật tham số (post-training) có chi phí triển khai thấp hơn học trong ngữ cảnh."
        ],
        "page": 28,
        "question_type": "So sánh các phương pháp",
        "reasoning_type": "method_comparison",
        "difficulty": "medium",
        "language": "vi",
        "source_file": "data/01_raw/01_sach/vi/VI_BK_001_AI Agents in Depth Tieng Viet.pdf",
    },
    {
        "id": "GOLD-01-011",
        "doc_id": "VI_BK_001_AI_Agents_in_Depth_Tieng_Viet",
        "chunk_id": "VI_BK_001_AI_Agents_in_Depth_Tieng_Viet_C001046",
        "relevant_chunk_ids": ["VI_BK_001_AI_Agents_in_Depth_Tieng_Viet_C001046"],
        "document_title": "Hiểu sâu về AI Agent: Nguyên lý thiết kế và thực hành kỹ thuật",
        "question": "Hãy giải thích ý nghĩa và các thành phần trong phương trình Bellman của thuật toán Q-learning: Q*(s, a) = r + γ max_{a'} Q*(s', a').",
        "query_variants": [
            "Phương trình Bellman trong học tăng cường Q-learning biểu diễn mối quan hệ đệ quy giữa phần thưởng hiện tại và giá trị tương lai như thế nào?",
            "Làm thế nào Q-learning đánh giá chất lượng của một cặp trạng thái và hành động dựa trên bước chuyển kế tiếp?"
        ],
        "key_points": [
            "Q*(s, a) ước lượng tổng phần thưởng kỳ vọng nếu thực hiện hành động a tại trạng thái s rồi tiếp tục đi theo chiến lược tối ưu",
            "r là phần thưởng ngay lập tức nhận được tại bước hiện tại",
            "γ max_{a'} Q*(s', a') là giá trị tối đa trong tương lai (có chiết khấu theo γ) có thể đạt được từ trạng thái tiếp theo s'",
            "Biểu diễn mối quan hệ đệ quy cốt lõi: giá trị thực của hành động bằng phần thưởng tức thì cộng giá trị tối ưu ở bước kế tiếp"
        ],
        "answer": (
            "Thuật toán Q-learning duy trì ước lượng giá trị Q*(s, a) cho mỗi cặp trạng thái–hành động, biểu thị tổng phần thưởng nhận được nếu thực hiện hành động a ở trạng thái s rồi tuân theo chiến lược tối ưu về sau. "
            "Phương trình Bellman Q*(s, a) = r + γ max_{a'} Q*(s', a') thể hiện mối quan hệ đệ quy cốt lõi: "
            "giá trị thực của một hành động bằng phần thưởng tức thì r nhận được ở bước hiện tại cộng với giá trị tối ưu lớn nhất trong tương lai (được chiết khấu bởi γ) có thể đạt được tại trạng thái kế tiếp s'."
        ),
        "evidence": (
            "Viết trực giác này thành một phương trình là mối quan hệ đệ quy cốt lõi của **Phương trình Bellman**(phương trình Bellman) nổi tiếng trong sách giáo khoa RL: "
            "**Giá trị thực của một hành động = phần thưởng ngay lập tức nhận được ở bước này + giá trị tối đa trong tương lai có thể đạt được sau khi đạt đến trạng thái tiếp theo**:\n\n"
            "\\[\nQ ^ {*} (s, a) = r + \\gamma \\max _ {a ^ {\\prime}} Q ^ {*} (s ^ {\\prime}, a ^ {\\prime})\n\\]"
        ),
        "evidence_clean": (
            "Phương trình Bellman biểu diễn mối quan hệ đệ quy cốt lõi trong học tăng cường: "
            "Q*(s, a) = r + γ max_{a'} Q*(s', a'), tức giá trị thực của một hành động bằng phần thưởng tức thì r cộng giá trị tối ưu chiết khấu có thể đạt được ở trạng thái kế tiếp."
        ),
        "must_not_claim": [
            "Không khẳng định Q*(s, a) chỉ xét phần thưởng tức thời r mà bỏ qua giá trị ở các trạng thái tương lai.",
            "Không khẳng định max_{a'} lấy giá trị nhỏ nhất hoặc trung bình thay vì giá trị lớn nhất ở trạng thái kế tiếp s'."
        ],
        "page": 310,
        "question_type": "Giải thích công thức, thuật toán",
        "reasoning_type": "formula_interpretation",
        "difficulty": "hard",
        "language": "vi",
        "source_file": "data/01_raw/01_sach/vi/VI_BK_001_AI Agents in Depth Tieng Viet.pdf",
    },
    {
        "id": "GOLD-01-012",
        "doc_id": "VI_BK_002_Co_so_tri_tue_nhan_tao",
        "chunk_id": "VI_BK_002_Co_so_tri_tue_nhan_tao_C000087",
        "relevant_chunk_ids": [
            "VI_BK_002_Co_so_tri_tue_nhan_tao_C000087",
            "VI_BK_002_Co_so_tri_tue_nhan_tao_C000088"
        ],
        "document_title": "Cơ sở Trí tuệ Nhân tạo",
        "question": "Tìm kiếm tối ưu kiểu tham lam (Greedy Best-First Search) đánh giá chi phí các nút bằng hàm nào và dựa trên giả định gì?",
        "query_variants": [
            "Khái niệm và công thức hàm đánh giá trong thuật toán Greedy Best-First Search là gì?",
            "Giải thích cách hàm ước lượng khoảng cách đường chim bay được sử dụng trong tìm kiếm tham lam."
        ],
        "key_points": [
            "Thuật toán ưu tiên mở rộng nút được ước lượng là gần đích nhất với kỳ vọng sớm đạt lời giải",
            "Đánh giá chi phí mỗi nút chỉ dựa trên hàm heuristic: f(n) = h(n)",
            "Ví dụ trong bài toán tìm đường đi, h_CB là khoảng cách đường chim bay từ thành phố hiện tại tới đích (như Hà Nội)",
            "Giá trị heuristic như h_CB không suy trực tiếp từ mô tả bài toán mà cần kinh nghiệm miền để liên hệ với độ dài đường đi thực tế"
        ],
        "answer": (
            "Tìm kiếm tối ưu kiểu tham lam (Greedy Best-First Search) mở rộng nút được đánh giá là gần đích nhất với kỳ vọng tìm ra lời giải nhanh nhất. "
            "Do đó, thuật toán chỉ đánh giá chi phí của nút dựa trên hàm heuristic: f(n) = h(n). "
            "Ví dụ trong bài toán tìm đường đi giữa các thành phố tới Hà Nội, hàm heuristic h_CB là khoảng cách đường chim bay—một đại lượng cần kinh nghiệm thực tế để ước lượng mức độ liên quan với độ dài đường đi thật."
        ),
        "evidence": (
            "Tìm kiểm tối ưu kiểu tham lam mở rộng nút gần đích nhất với hi vọng cách làm này sẽ dẫn đến lời giải một cách nhanh nhất. "
            "Do đó thuật toán này đánh giá chi phí của các nút chi dựa trên hàm heuristic:\n\n\\[\nf (n) = h (n).\n\\]"
        ),
        "evidence_clean": (
            "Tìm kiếm tối ưu kiểu tham lam mở rộng nút gần đích nhất với hy vọng dẫn đến lời giải nhanh nhất, "
            "do đó chỉ đánh giá chi phí các nút dựa trên hàm heuristic: f(n) = h(n)."
        ),
        "must_not_claim": [
            "Không khẳng định Greedy Best-First Search cộng thêm chi phí đường đi đã đi g(n) vào f(n).",
            "Không khẳng định giá trị h_CB có thể suy ra hoàn toàn từ mô tả bài toán mà không cần tri thức kinh nghiệm."
        ],
        "page": 56,
        "question_type": "Định nghĩa, khái niệm",
        "reasoning_type": "conceptual_taxonomy",
        "difficulty": "easy",
        "language": "vi",
        "source_file": "data/01_raw/01_sach/vi/VI_BK_002_Co so tri tue nhan tao.pdf",
    },
    {
        "id": "GOLD-01-013",
        "doc_id": "VI_BK_003_Giao_trinh_thuat_toan",
        "chunk_id": "VI_BK_003_Giao_trinh_thuat_toan_C000026",
        "relevant_chunk_ids": ["VI_BK_003_Giao_trinh_thuat_toan_C000026"],
        "document_title": "Giáo trình Thuật toán (Introduction to Algorithms - Bản dịch tiếng Việt)",
        "question": "Nguyên lý hoạt động của thuật toán sắp xếp chèn (insertion sort) diễn ra như thế nào, và nó phù hợp với kích thước dữ liệu nào?",
        "query_variants": [
            "Mô tả cách hoạt động của phương pháp sắp xếp chèn qua ví dụ xếp bài tây.",
            "Thuật toán insertion sort tìm đúng vị trí cho phần tử mới bằng cách duyệt và so sánh theo chiều nào?"
        ],
        "key_points": [
            "Là thuật toán hiệu quả cho việc sắp xếp tập phần tử có số lượng nhỏ",
            "Hoạt động giống cách xếp bài: bắt đầu với tay trái rỗng và các lá bài đặt trên bàn",
            "Lần lượt lấy từng phần tử mới từ bàn để chèn vào đúng vị trí trong dãy đã sắp xếp trên tay",
            "Để tìm đúng vị trí, so sánh phần tử cần chèn với các phần tử đã có theo chiều từ phải qua trái"
        ],
        "answer": (
            "Sắp xếp chèn (insertion sort) là thuật toán hiệu quả khi sắp xếp số lượng phần tử nhỏ. "
            "Nguyên lý hoạt động tương tự cách xếp một tay bài: bắt đầu với tay trái trống, lần lượt lấy từng lá bài trên bàn và chèn vào đúng vị trí trong tay. "
            "Để xác định vị trí chèn, thuật toán so sánh phần tử mới với từng phần tử đã được sắp xếp sẵn theo chiều từ phải sang trái."
        ),
        "evidence": (
            "Trước tiên, ta tìm hiểu phương pháp sắp xếp chèn [insertion sort], dây là một thuật toán hiệu quả để sắp xếp các thành phần có số lượng nhỏ. "
            "Kỹ thuật sắp xếp chèn làm việc giống như cách thức mà nhiều người xếp một tay bài tây hay bài rumi. "
            "Ta bắt đầu bằng một tay trái trắng với các lá bài tung sắp trên bàn. Sau đó, lần lượt dỡ từng lá bài một ra khởi bàn rời chèn nó vào đúng vị trí trong tay trái. "
            "Đề tìm đúng vị trí cho một lá bài, ta so sánh nó với mỗi lá bài sẵn có trong tay, từ phải qua trái, như minh họa trong Hình 1.1."
        ),
        "evidence_clean": (
            "Sắp xếp chèn (insertion sort) là một thuật toán hiệu quả để sắp xếp các thành phần có số lượng nhỏ. "
            "Cách làm việc giống như xếp một tay bài tây: bắt đầu bằng tay trái trống với các lá bài úp trên bàn, sau đó lần lượt lấy từng lá bài ra khỏi bàn rồi chèn vào đúng vị trí trong tay trái. "
            "Để tìm đúng vị trí cho một lá bài, ta so sánh nó với mỗi lá bài đã có trong tay theo chiều từ phải qua trái."
        ),
        "must_not_claim": [
            "Không khẳng định sắp xếp chèn tối ưu cho mọi kích thước đầu vào khổng lồ thay vì hiệu quả cho số lượng nhỏ.",
            "Không khẳng định quá trình tìm vị trí chèn so sánh từ trái qua phải trong mô tả này."
        ],
        "page": 18,
        "question_type": "Nguyên lý hoạt động",
        "reasoning_type": "algorithm_steps",
        "difficulty": "easy",
        "language": "vi",
        "source_file": "data/01_raw/01_sach/vi/VI_BK_003_Giao trinh thuat toan.pdf",
    },
    {
        "id": "GOLD-01-014",
        "doc_id": "VI_BK_004_Giao_trinh_tri_tue_nhan_tao",
        "chunk_id": "VI_BK_004_Giao_trinh_tri_tue_nhan_tao_C000062",
        "relevant_chunk_ids": ["VI_BK_004_Giao_trinh_tri_tue_nhan_tao_C000062"],
        "document_title": "Giáo trình Trí tuệ Nhân tạo",
        "question": "Khi phân tích độ phức tạp bài toán, trường hợp nào nên áp dụng tìm kiếm heuristic thay cho cài đặt thuật toán chính xác, và một thuật toán cần đáp ứng các đặc trưng nào?",
        "query_variants": [
            "Điều kiện vận dụng tìm kiếm heuristic so với thuật toán có độ phức tạp đa thức là gì?",
            "Nêu các đặc trưng và hình thức biểu diễn chuẩn của một thuật toán giải quyết bài toán."
        ],
        "key_points": [
            "Nếu bài toán có độ phức tạp cấp hàm đa thức thì tiến hành cài đặt thuật toán chính xác bình thường",
            "Nếu độ phức tạp ở cấp hàm mũ thì vận dụng tìm kiếm heuristic (tìm kiếm xấp xỉ, gần đúng) dựa vào hàm ước lượng để chọn hướng đi triển vọng",
            "Thuật toán phải có 5 đặc trưng: dữ liệu vào/ra, tính xác định, tính đúng đắn, tính dừng và tính hiệu quả",
            "Thuật toán được biểu diễn bằng ngôn ngữ tự nhiên, lưu đồ hoặc mã giả"
        ],
        "answer": (
            "Khi bài toán chỉ có độ phức tạp cấp hàm đa thức, ta tiến hành cài đặt và viết chương trình giải chính xác. "
            "Ngược lại, khi thuật toán có độ phức tạp cấp hàm mũ, cần vận dụng tìm kiếm heuristic—sử dụng hàm ước lượng thô để tìm kiếm xấp xỉ, gần đúng theo hướng đi có triển vọng nhằm chọn đỉnh kế tiếp. "
            "Ngoài ra, một thuật toán chuẩn phải có đủ các đặc trưng: dữ liệu vào, dữ liệu ra, tính xác định, tính đúng đắn, tính dừng và tính hiệu quả; "
            "và có thể biểu diễn bằng ngôn ngữ tự nhiên, lưu đồ hoặc mã giả."
        ),
        "evidence": (
            "Trường hợp bài toán có độ phức tạp cấp hàm đa thức thì ta tiền hành cài đặt và viết chương trình. "
            "Trường hợp thuật toán có độ phức tạp cấp hàm mũ thì ta đưa ra cách tìm kiếm xấp xi, gần đúng bằng cách dựa vào thuật giải heuristic. "
            "Đây là đánh giá thô các ước lượng nhằm tìm hướng đi có triển vọng và việc lựa chọn định kế tiếp phụ thuộc vào hàm ước lượng."
        ),
        "evidence_clean": (
            "Trường hợp bài toán có độ phức tạp cấp hàm đa thức thì tiến hành cài đặt và viết chương trình. "
            "Trường hợp thuật toán có độ phức tạp cấp hàm mũ thì áp dụng tìm kiếm xấp xỉ, gần đúng dựa vào giải thuật heuristic—"
            "đánh giá thô các ước lượng nhằm tìm hướng đi có triển vọng và lựa chọn đỉnh kế tiếp theo hàm ước lượng."
        ),
        "must_not_claim": [
            "Không khẳng định tìm kiếm heuristic đảm bảo lời giải chính xác tuyệt đối như bài toán đa thức.",
            "Không bỏ sót tính dừng hoặc tính xác định trong các đặc trưng của thuật toán."
        ],
        "page": 39,
        "question_type": "Vận dụng kiến thức",
        "reasoning_type": "practical_application",
        "difficulty": "medium",
        "language": "vi",
        "source_file": "data/01_raw/01_sach/vi/VI_BK_004_Giao trinh tri tue nhan tao.pdf",
    },
    {
        "id": "GOLD-01-015",
        "doc_id": "VI_BK_005_He_mo_mang_noron_va_ung_dung",
        "chunk_id": "VI_BK_005_He_mo_mang_noron_va_ung_dung_C000019",
        "relevant_chunk_ids": [
            "VI_BK_005_He_mo_mang_noron_va_ung_dung_C000018",
            "VI_BK_005_He_mo_mang_noron_va_ung_dung_C000019"
        ],
        "document_title": "Hệ mờ, Mạng nơ-ron và Ứng dụng",
        "question": "Hãy giải thích công thức Nguyên lý suy rộng của Zadeh khi mở rộng một hàm f: X → Y sang các tập mờ đầu vào A_i.",
        "query_variants": [
            "Công thức tính hàm thuộc của tập mờ đầu ra theo nguyên lý suy rộng Zadeh hoạt động như thế nào?",
            "Giải thích vai trò của cận trên đúng, phép lấy nhỏ nhất và tập nghịch ảnh khi mở rộng hàm thông thường sang tập mờ."
        ],
        "key_points": [
            "Mỗi biến vào x_i nhận giá trị là tập mờ A_i với hàm thuộc μ_{A_i}(x_i), qua hàm f: X → Y tạo ra tập mờ đầu ra B trên Y",
            "Nếu nghịch ảnh f^{-1}(y) khác rỗng, độ thuộc μ_B được lấy sup trên tất cả bộ x ∈ f^{-1}(y) của min(μ_{A_1}(x_1), ..., μ_{A_n}(x_n))",
            "Nếu nghịch ảnh f^{-1}(y) rỗng thì giá trị hàm thuộc bằng 0",
            "Nghịch ảnh f^{-1}(y) là tập mọi vector x = (x_1, ..., x_n) ∈ X thỏa f(x) = y"
        ],
        "answer": (
            "Nguyên lý suy rộng của Zadeh cho phép ánh xạ các tập mờ đầu vào A₁, ..., Aₙ (với hàm thuộc μ_{A_i}(x_i)) qua hàm thông thường f: X → Y để thu được tập mờ đầu ra B trên Y. "
            "Cụ thể, với mỗi y ∈ Y, ta xét tập nghịch ảnh f⁻¹(y) = {x = (x₁, ..., xₙ) ∈ X : f(x) = y}: "
            "nếu f⁻¹(y) = ∅ thì độ thuộc bằng 0; nếu f⁻¹(y) ≠ ∅ thì hàm thuộc của B được tính bằng cận trên đúng (sup) trên mọi x ∈ f⁻¹(y) của giá trị nhỏ nhất min(μ_{A₁}(x₁), ..., μ_{Aₙ}(xₙ))."
        ),
        "evidence": (
            "\\[\n\\mu_ {B} (x) = \\left\\{ \\begin{array}{l l} \\sup \\{\\min (\\mu_ {A _ {1}} (x _ {1}), \\dots , \\mu_ {A _ {n}} (x _ {n}): x \\in f ^ {- 1} (y) \\} & \\text {neu} f ^ {- 1} (y) \\neq \\emptyset \\\\ 0 & \\text {neu} f ^ {- 1} (y) = \\emptyset \\end{array} \\right.\n\\]"
        ),
        "evidence_clean": (
            "Theo nguyên lý suy rộng Zadeh, hàm thuộc đầu ra là sup{min(μ_{A₁}(x₁), ..., μ_{Aₙ}(xₙ)) : x ∈ f⁻¹(y)} nếu f⁻¹(y) ≠ ∅, và bằng 0 nếu f⁻¹(y) = ∅."
        ),
        "must_not_claim": [
            "Không khẳng định hàm thuộc đầu ra bằng inf của max thay vì sup của min.",
            "Không khẳng định giá trị đầu ra khác 0 khi tập nghịch ảnh f⁻¹(y) rỗng."
        ],
        "page": 14,
        "question_type": "Giải thích công thức, thuật toán",
        "reasoning_type": "formula_interpretation",
        "difficulty": "hard",
        "language": "vi",
        "source_file": "data/01_raw/01_sach/vi/VI_BK_005_He mo mang noron va ung dung.pdf",
    },
    {
        "id": "GOLD-01-016",
        "doc_id": "VI_BK_006_Phan_tich_thong_ke_khai_pha_du_lieu",
        "chunk_id": "VI_BK_006_Phan_tich_thong_ke_khai_pha_du_lieu_C000048",
        "relevant_chunk_ids": [
            "VI_BK_006_Phan_tich_thong_ke_khai_pha_du_lieu_C000047",
            "VI_BK_006_Phan_tich_thong_ke_khai_pha_du_lieu_C000048"
        ],
        "document_title": "Phân tích Thống kê và Khai phá Dữ liệu",
        "question": "So sánh hệ thống dữ liệu hướng tính toán (RDBMS) và cơ sở dữ liệu hướng người dùng trong bài toán quản lý và khai phá dữ liệu.",
        "query_variants": [
            "Nhược điểm của cơ sở dữ liệu hướng tính toán so với dữ liệu hướng người dùng là gì?",
            "Tại sao cơ sở dữ liệu hướng người dùng lại thuận tiện hơn cho việc xây dựng bản ghi phân tích khách hàng (CAR)?"
        ],
        "key_points": [
            "Hệ thống hướng tính toán hiệu quả cho tác vụ xử lý giao dịch/định hướng tính toán nhưng khó quản lý người dùng",
            "Một người dùng có thể có nhiều tài khoản hoặc một tài khoản thuộc nhiều người nên RDBMS khó liên kết hoạt động về đúng người dùng xác định",
            "Lưu trữ dữ liệu hướng người dùng giúp trích xuất thông tin và xây dựng bản ghi phân tích khách hàng (CAR) thuận tiện hơn"
        ],
        "answer": (
            "Hệ thống dữ liệu hướng tính toán xử lý hiệu quả các mục đích tính toán thông thường nhưng gặp nhược điểm khi quản lý người dùng: "
            "do quan hệ nhiều–nhiều giữa người và tài khoản (một người có thể sở hữu nhiều tài khoản hoặc nhiều người dùng chung một tài khoản), RDBMS khó gắn kết công việc với một người dùng xác định. "
            "Ngược lại, cơ sở dữ liệu hướng người dùng tổ chức dữ liệu xoay quanh từng người dùng, nhờ đó việc trích xuất thông tin để xây dựng bản ghi phân tích khách hàng (CAR) trở nên thuận tiện hơn."
        ),
        "evidence": (
            "Các hệ thống hướng tính toán là hoàn toàn hiệu quả cho mục đích định hướng, nhưng có nhược điểm: khó quản lí người dùng do việc tính toán. "
            "Một người có thể có một tài khoản hay nhiều tài khoản; một tài khoản có thể do nhiều người sở hữu. Như vậy RDBMS sẽ khó liên hệ công việc với người dùng xác định.\n\n"
            "Khi lưu trữ dữ liệu theo dạng phù hợp với người dùng, việc trích thông tin để xây dựng bản ghi phân tích khách hàng CAR³ sẽ thuận tiện."
        ),
        "evidence_clean": (
            "Các hệ thống hướng tính toán hiệu quả cho mục đích định hướng tính toán nhưng khó quản lý người dùng vì một người có thể có nhiều tài khoản và một tài khoản có thể do nhiều người sở hữu, khiến RDBMS khó gắn kết công việc với người dùng xác định. "
            "Ngược lại, lưu trữ dữ liệu hướng người dùng giúp trích xuất thông tin để xây dựng bản ghi phân tích khách hàng (CAR) thuận tiện."
        ),
        "must_not_claim": [
            "Không khẳng định RDBMS quản lý quan hệ nhiều người dùng – nhiều tài khoản dễ dàng hơn cơ sở dữ liệu hướng người dùng.",
            "Không khẳng định hệ thống hướng tính toán không hiệu quả đối với mục đích tính toán thông thường."
        ],
        "page": 41,
        "question_type": "So sánh các phương pháp",
        "reasoning_type": "method_comparison",
        "difficulty": "medium",
        "language": "vi",
        "source_file": "data/01_raw/01_sach/vi/VI_BK_006_Phan tich thong ke khai pha du lieu.pdf",
    },
    {
        "id": "GOLD-01-017",
        "doc_id": "VI_BK_007_Tri_tue_nhan_tao_Do_Trung_Tuan",
        "chunk_id": "VI_BK_007_Tri_tue_nhan_tao_Do_Trung_Tuan_C000188",
        "relevant_chunk_ids": [
            "VI_BK_007_Tri_tue_nhan_tao_Do_Trung_Tuan_C000188",
            "VI_BK_007_Tri_tue_nhan_tao_Do_Trung_Tuan_C000189"
        ],
        "document_title": "Trí tuệ Nhân tạo (Đỗ Trung Tuấn)",
        "question": "Cơ chế chứng minh bằng phản chứng và tạo vật giải (resolvent) trong hệ thống suy diễn logic hoạt động như thế nào?",
        "query_variants": [
            "Nguyên lý tạo vật giải (resolvent) trong phép hợp giải logic để chứng minh mệnh đề P là gì?",
            "Giải thích cách kết hợp phủ định mục tiêu với tập tiên đề để rút gọn các mệnh đề đối ngẫu trong suy diễn logic."
        ],
        "key_points": [
            "Thay vì chứng minh trực tiếp mệnh đề đích P đúng, phương pháp chứng minh phủ định ¬P không thể đúng (phản chứng)",
            "Phép hợp giải kết hợp tập tiên đề đã cho với phủ định của điều cần chứng minh để tạo biểu thức mới gọi là vật giải (resolvent)",
            "Khi kết hợp hai mệnh đề như (A ∨ B) ∧ (¬B ∨ C), cặp hạng tử đối ngẫu B và ¬B tự triệt tiêu để sinh ra vật giải A ∨ C"
        ],
        "answer": (
            "Chiến lược chứng minh bằng phản chứng không chứng minh trực tiếp mệnh đề đích P mà chứng minh rằng phủ định của nó (¬P) không thể đúng. "
            "Phương pháp này kết hợp tập các tiên đề đã biết với phủ định của điều cần chứng minh và áp dụng phép tạo vật giải (resolvent) thông qua phép hợp (AND): "
            "ví dụ từ hai mệnh đề A ∨ B và ¬B ∨ C, cặp biến đối lập B và ¬B sẽ triệt tiêu nhau để rút gọn thành vật giải mới là A ∨ C."
        ),
        "evidence": (
            "Thực ra phương pháp này chứng minh phủ định của P. tức –P, không thể đúng được. Do vậy nó có tên là chứng minh bằng phản chứng. "
            "Phương pháp giải dưa ra biểu thức mới, gọi là vật giải (resolvent) bằng cách hợp các tiến để và phủ định của điều phải chứng minh.\n\n"
            "Dế minh họa cho cách giải, giả sử có hai tiên để đ dạng A v B và -B v C. Phương pháp tạo vật giải bằng cách dùng logic AND :\n\n"
            "\\[\n(A \\vee B) \\wedge (\\neg B \\vee C) = A \\vee C\n\\]"
        ),
        "evidence_clean": (
            "Phương pháp chứng minh bằng phản chứng chứng minh phủ định của P (tức ¬P) không thể đúng, đồng thời tạo biểu thức mới gọi là vật giải (resolvent) bằng cách kết hợp các tiên đề và phủ định của điều phải chứng minh: "
            "ví dụ (A ∨ B) ∧ (¬B ∨ C) = A ∨ C do B và ¬B tự triệt tiêu."
        ),
        "must_not_claim": [
            "Không khẳng định phương pháp phản chứng giữ nguyên đích P mà không lấy phủ định ¬P.",
            "Không khẳng định cặp biến cùng dấu (như B và B) sẽ tự triệt tiêu khi tạo vật giải."
        ],
        "page": 85,
        "question_type": "Nguyên lý hoạt động",
        "reasoning_type": "causal_mechanism",
        "difficulty": "medium",
        "language": "vi",
        "source_file": "data/01_raw/01_sach/vi/VI_BK_007_Tri tue nhan tao Do Trung Tuan.pdf",
    },
    {
        "id": "GOLD-01-018",
        "doc_id": "VI_BK_008_Tri_tue_nhan_tao_Lap_trinh_tien_hoa",
        "chunk_id": "VI_BK_008_Tri_tue_nhan_tao_Lap_trinh_tien_hoa_C000233",
        "relevant_chunk_ids": ["VI_BK_008_Tri_tue_nhan_tao_Lap_trinh_tien_hoa_C000233"],
        "document_title": "Trí tuệ Nhân tạo: Lập trình Tiến hóa",
        "question": "Trong phương pháp thưởng phạt động của Joines và Houck, thành phần (C × t)^α tác động thế nào đến các cá thể không thỏa mãn ràng buộc khi tiến trình tiến hóa tiến gần về cuối?",
        "query_variants": [
            "Tại sao hàm lượng giá thưởng phạt động của Joines và Houck lại tăng áp lực phạt theo số thế hệ?",
            "Ưu điểm của hàm phạt động so với việc định nghĩa nhiều cấp độ vi phạm tĩnh trong thuật toán tiến hóa là gì?"
        ],
        "key_points": [
            "Công thức lượng giá tại thế hệ t là eval(x) = f(x) + (c × t)^α Σ_{j=1}^m f_j^β(x), thường chọn C = 0.5, α = β = 2",
            "Phương pháp cần ít tham số hơn nhiều và không cần định nghĩa nhiều cấp độ vi phạm thủ công",
            "Khi thế hệ t tăng lên về cuối tiến trình, thừa số (C × t)^α nhận giá trị lớn dần",
            "Điều này làm tăng mạnh áp lực phạt lên các lời giải không thỏa mãn ràng buộc ở các thế hệ sau"
        ],
        "answer": (
            "Phương pháp thưởng phạt động của Joines và Houck đánh giá mỗi cá thể ở thế hệ t theo công thức eval(x) = f(x) + (c × t)^α Σ_{j=1}^m f_j^β(x) (với cấu hình thường dùng C = 0.5, α = β = 2). "
            "So với cách đặt nhiều mức phạt tĩnh, phương pháp này cần rất ít tham số và tự động điều chỉnh áp lực chọn lọc: "
            "khi thuật toán tiến về cuối (giá trị thế hệ t lớn), hệ số (C × t)^α tăng mạnh, tạo áp lực phạt ngày càng cao đối với các lời giải vi phạm ràng buộc."
        ),
        "evidence": (
            "Các cá thể được lượng giá (tại lần lặp t) theo công thức:\n\n"
            "\\[\ne v a l (x) = f (x) + (c \\times t) ^ {\\alpha} \\sum_ {j = 1} ^ {m} f _ {j} ^ {\\beta} (x)\n\\]\n\n"
            "trong đó, C, α và β là những hàng số. Các tác giả chọn C=0.5, α = β = 2. Phương pháp cần ít tham số hơn nhiều so với phương pháp trước. "
            "Cũng vậy, thay vì định nghĩa nhiều cấp độ vi phạm, áp lực trên những lời giải không thỏa mãn tăng lên do (C\\*t)\\*α thành phần của số hạng thường phạt: "
            "về cuối tiến trình (khi thể hệ t lớn), thành phần này chấp nhận các giá trị lớn."
        ),
        "evidence_clean": (
            "Các cá thể được lượng giá tại lần lặp t theo công thức eval(x) = f(x) + (c × t)^α Σ_{j=1}^m f_j^β(x), với C = 0.5, α = β = 2. "
            "Phương pháp cần ít tham số hơn nhiều, và thay vì định nghĩa nhiều cấp độ vi phạm, áp lực lên các lời giải không thỏa mãn tăng dần nhờ thành phần (C×t)^α đạt giá trị lớn về cuối tiến trình khi thế hệ t tăng."
        ),
        "must_not_claim": [
            "Không khẳng định áp lực phạt của phương pháp thưởng phạt động giảm dần khi thế hệ t tăng lớn.",
            "Không khẳng định phương pháp này đòi hỏi định nghĩa nhiều cấp độ vi phạm tĩnh hơn phương pháp trước."
        ],
        "page": 67,
        "question_type": "Vận dụng kiến thức",
        "reasoning_type": "practical_application",
        "difficulty": "hard",
        "language": "vi",
        "source_file": "data/01_raw/01_sach/vi/VI_BK_008_Tri tue nhan tao Lap trinh tien hoa.pdf",
    },
]

GOLD_02: list[dict] = [
    {
        "id": "GOLD-02-001",
        "doc_id": "EN_TX_001_R17A1204_Artificial_Intelligence",
        "chunk_id": "EN_TX_001_R17A1204_Artificial_Intelligence_C000058",
        "relevant_chunk_ids": ["EN_TX_001_R17A1204_Artificial_Intelligence_C000058"],
        "document_title": "Artificial Intelligence (R17A1204 Lecture Notes)",
        "question": "How is an agent function distinguished from an agent program, and how does the simple two-square vacuum-cleaner agent operate?",
        "query_variants": [
            "What is the difference between an agent function and an agent program in intelligent agents?",
            "Describe the vacuum-cleaner world example used to illustrate percept-to-action rules."
        ],
        "key_points": [
            "An agent function is an abstract mathematical description mapping percept sequences to actions",
            "An agent program is the concrete software implementation running on the agent architecture",
            "In the two-square (A and B) vacuum-cleaner world, the agent perceives its current square and whether dirt is present",
            "Its simple rule is: if the current square is dirty then suck, otherwise move to the other square"
        ],
        "answer": (
            "The agent function is an abstract mathematical mapping from percepts to actions, whereas the agent program is the concrete implementation executing on the physical or software agent architecture. "
            "In the two-location vacuum-cleaner example (squares A and B), the agent perceives its location and whether the current square has dirt, and can move left, move right, suck dirt, or do nothing. "
            "A simple agent function follows the rule: if the current square is dirty, suck; otherwise, move to the other square."
        ),
        "evidence": (
            "It is important to keep these two ideas distinct. The agent function is an abstract mathematical description; "
            "the agent program is a concrete implementation, running on the agent architecture.\n\n"
            "To illustrate these ideas, we will use a very simple example-the vacuum-cleaner world shown in **Fig 2.1.5**. "
            "This particular world has just two locations: squares A and B. The vacuum agent perceives which square it is in and whether there is dirt in the square. "
            "It can choose to move left, move right, suck up the dirt, or do nothing. One very simple agent function is the following: "
            "if the current square is dirty, then suck, otherwise move to the other square."
        ),
        "evidence_clean": (
            "The agent function is an abstract mathematical description, whereas the agent program is a concrete implementation running on the agent architecture. "
            "In the two-location (A and B) vacuum-cleaner world, the agent perceives its square and dirt presence and follows: if dirty then suck, otherwise move to the other square."
        ),
        "must_not_claim": [
            "Do not claim that the agent function and agent program are identical concepts.",
            "Do not claim that the simple vacuum agent stays idle on a clean square instead of moving to the other square."
        ],
        "page": 14,
        "question_type": "Định nghĩa, khái niệm",
        "reasoning_type": "conceptual_taxonomy",
        "difficulty": "easy",
        "language": "en",
        "source_file": "data/01_raw/02_giao-trinh/en/EN_TX_001_R17A1204 Artificial Intelligence.pdf",
    },
    {
        "id": "GOLD-02-002",
        "doc_id": "EN_TX_001_R17A1204_Artificial_Intelligence",
        "chunk_id": "EN_TX_001_R17A1204_Artificial_Intelligence_C000132",
        "relevant_chunk_ids": ["EN_TX_001_R17A1204_Artificial_Intelligence_C000132"],
        "document_title": "Artificial Intelligence (R17A1204 Lecture Notes)",
        "question": "How does Best-First Search combine the strengths of Depth-First Search and Breadth-First Search using OPEN and CLOSED structures?",
        "query_variants": [
            "Compare Best-First Search with DFS and BFS, and explain the roles of the OPEN and CLOSED lists.",
            "How does a heuristic priority queue allow graph search to avoid dead-end traps while switching paths dynamically?"
        ],
        "key_points": [
            "DFS can find a solution without expanding every node, while BFS avoids getting trapped in dead ends",
            "Best-First Search combines both by picking the most promising node at each step and switching to another branch at the same level if newly generated nodes look worse",
            "OPEN is a priority queue of heuristic-evaluated nodes awaiting expansion (most promising at the front)",
            "CLOSED stores already generated/expanded nodes so graph search avoids revisiting states"
        ],
        "answer": (
            "Best-First Search blends Depth-First Search (which can reach solutions without computing all nodes) and Breadth-First Search (which avoids dead-end traps). "
            "At each step it expands the most promising node; if its successors appear less promising than an unexpanded node elsewhere, the search switches branches rather than staying committed to one path. "
            "To manage this in a graph, OPEN maintains a priority queue of heuristic-evaluated but unexpanded nodes ordered by promise, while CLOSED records already generated nodes."
        ),
        "evidence": (
            "Depth first is good because a solution can be found without computing all nodes and breadth first is good because it does not get trapped in dead ends.\n\n"
            "The best first search allows us to switch between paths thus gaining the benefit of both approaches. At each step the most promising node is chosen. "
            "If one of the nodes chosen generates nodes that are less promising it is possible to choose another at the same level and in effect the search changes from depth to breadth. "
            "If on analysis these are no better than this previously unexpanded node and branch is not forgotten and the search method reverts to the\n\n"
            "**OPEN** is a priorityqueue of nodes that have been evaluated by the heuristic function but which have not yet been expanded into successors. The most promising nodes are at the front.\n\n"
            "**CLOSED** are nodes that have already been generated and these nodes must be stored because a graph is being used in preference to a tree."
        ),
        "evidence_clean": (
            "Depth-first search can find a solution without computing all nodes, while breadth-first search avoids dead-end traps. "
            "Best-first search combines both by selecting the most promising node at each step and switching branches when needed, using OPEN (a priority queue of evaluated unexpanded nodes) and CLOSED (already generated graph nodes)."
        ),
        "must_not_claim": [
            "Do not claim that CLOSED stores unexpanded frontier nodes while OPEN stores already expanded nodes.",
            "Do not claim that Best-First Search cannot switch back to previously generated branches."
        ],
        "page": 43,
        "question_type": "So sánh các phương pháp",
        "reasoning_type": "method_comparison",
        "difficulty": "medium",
        "language": "en",
        "source_file": "data/01_raw/02_giao-trinh/en/EN_TX_001_R17A1204 Artificial Intelligence.pdf",
    },
    {
        "id": "GOLD-02-003",
        "doc_id": "EN_TX_001_R17A1204_Artificial_Intelligence",
        "chunk_id": "EN_TX_001_R17A1204_Artificial_Intelligence_C000137",
        "relevant_chunk_ids": ["EN_TX_001_R17A1204_Artificial_Intelligence_C000137"],
        "document_title": "Artificial Intelligence (R17A1204 Lecture Notes)",
        "question": "Under what condition on the heuristic function h(n) is A* search guaranteed to be admissible, and what other formal properties does A* satisfy?",
        "query_variants": [
            "What condition ensures A* finds an optimal solution first, and what are A*'s completeness and efficiency properties?",
            "When is an informed graph search algorithm guaranteed to return an optimal solution and remain complete?"
        ],
        "key_points": [
            "A* is admissible (the first solution it finds is optimal, provided a solution exists) when h(n) ≤ h*(n) for every node n",
            "A* is complete (guaranteed to find a solution if one exists)",
            "A* is optimally efficient for a given heuristic",
            "A* is substantially more efficient than uninformed search"
        ],
        "answer": (
            "A* search is admissible—meaning the first solution it finds is guaranteed to be optimal when a solution exists—under the condition that the heuristic never overestimates the true remaining cost: h(n) ≤ h*(n) for every node n. "
            "In addition to admissibility, A* is complete, optimally efficient for a given heuristic, and much more efficient than uninformed search algorithms."
        ),
        "evidence": (
            "The algorithm $\\mathsf { A } ^ { * }$ is admissible. This means that provided a solution exists, the first solution found by $\\mathsf { A } ^ { * }$ is an optimal solution. $\\mathsf { A } ^ { * }$ is admissible under the following conditions:\n\n"
            " Heuristic function: for every node n , $h ( n ) \\leq h ^ { * } ( n )$\n\n"
            "$\\mathsf { A } ^ { * }$ is also complete.\n\n"
            "$\\mathsf { A } ^ { * }$ is optimally efficient for a given heuristic.\n\n"
            "$\\mathsf { A } ^ { * }$ is much more efficient that uninformed search."
        ),
        "evidence_clean": (
            "A* is admissible (provided a solution exists, its first found solution is optimal) when h(n) ≤ h*(n) for every node n. "
            "A* is also complete, optimally efficient for a given heuristic, and much more efficient than uninformed search."
        ),
        "must_not_claim": [
            "Do not claim that A* remains admissible when h(n) overestimates the true cost h*(n).",
            "Do not claim that A* is incomplete."
        ],
        "page": 49,
        "question_type": "Vận dụng kiến thức",
        "reasoning_type": "practical_application",
        "difficulty": "medium",
        "language": "en",
        "source_file": "data/01_raw/02_giao-trinh/en/EN_TX_001_R17A1204 Artificial Intelligence.pdf",
    },
    {
        "id": "GOLD-02-004",
        "doc_id": "EN_TX_001_R17A1204_Artificial_Intelligence",
        "chunk_id": "EN_TX_001_R17A1204_Artificial_Intelligence_C000193",
        "relevant_chunk_ids": [
            "EN_TX_001_R17A1204_Artificial_Intelligence_C000193",
            "EN_TX_001_R17A1204_Artificial_Intelligence_C000194"
        ],
        "document_title": "Artificial Intelligence (R17A1204 Lecture Notes)",
        "question": "In first-order logic inference, what are unification, standardizing apart, and the Most General Unifier (MGU)?",
        "query_variants": [
            "Define UNIFY(p, q), explain why standardizing apart is needed when variables clash, and define MGU.",
            "How do first-order inference algorithms resolve variable name collisions and choose the least restrictive substitution?"
        ],
        "key_points": [
            "Unification finds a substitution θ such that SUBST(θ, p) = SUBST(θ, q), making two logical expressions identical",
            "Standardizing apart renames shared variable names (e.g., X → Y in Knows(X, Elizabeth)) so a single variable is not forced to bind to two incompatible constants",
            "When multiple unifiers exist (e.g., {y/John, x/z} vs {y/John, x/John, z/John}), every unifiable pair has a single Most General Unifier (MGU) that commits to the fewest unnecessary variable bindings"
        ],
        "answer": (
            "Unification is the core first-order inference operation UNIFY(p, q) = θ that finds a substitution θ making two expressions identical: SUBST(θ, p) = SUBST(θ, q). "
            "When two expressions share the same variable name (such as x in Knows(John, x) and Knows(x, Elizabeth)), unification fails because x cannot simultaneously equal John and Elizabeth; "
            "renaming one variable (e.g., X → Y) without changing meaning is called standardizing apart. "
            "Finally, when multiple unifiers exist—such as {y/John, x/z} versus {y/John, x/John, z/John}—each unifiable pair admits a unique Most General Unifier (MGU), here {y/John, x/z}."
        ),
        "evidence": (
            "It is the process used to find substitutions that make different logical expressions look identical.\n\n"
            "**Unification** is a key component of all first-order Inference algorithms.\n\n"
            "UNIFY (p, q) = θ where SUBST (θ, p) = SUBST (θ, q) θ is our unifier value (if one exists)."
        ),
        "evidence_clean": (
            "Unification finds substitutions θ such that SUBST(θ, p) = SUBST(θ, q), making different logical expressions identical. "
            "Renaming clashing variables (standardizing apart) avoids false failures, and every unifiable pair has a single Most General Unifier (MGU)."
        ),
        "must_not_claim": [
            "Do not claim that renaming a quantified variable in standardizing apart changes the logical meaning of the expression.",
            "Do not claim that a unifiable pair of expressions has multiple distinct MGUs."
        ],
        "page": 90,
        "question_type": "Định nghĩa, khái niệm",
        "reasoning_type": "conceptual_taxonomy",
        "difficulty": "medium",
        "language": "en",
        "source_file": "data/01_raw/02_giao-trinh/en/EN_TX_001_R17A1204 Artificial Intelligence.pdf",
    },
    {
        "id": "GOLD-02-005",
        "doc_id": "EN_TX_001_R17A1204_Artificial_Intelligence",
        "chunk_id": "EN_TX_001_R17A1204_Artificial_Intelligence_C000222",
        "relevant_chunk_ids": ["EN_TX_001_R17A1204_Artificial_Intelligence_C000222"],
        "document_title": "Artificial Intelligence (R17A1204 Lecture Notes)",
        "question": "How can domain-independent admissible heuristics be derived automatically for automated planning, and why is factored representation essential compared to atomic states?",
        "query_variants": [
            "Why does planning's factored state representation allow automatic domain-independent heuristics unlike atomic search?",
            "Explain how relaxed problems produce admissible heuristics for A* planning search."
        ],
        "key_points": [
            "An admissible heuristic h(s) never overestimates distance to the goal, enabling A* to find optimal plans",
            "An admissible heuristic is derived by constructing a simpler relaxed problem whose exact solution cost serves as the heuristic for the original problem",
            "Atomic states cannot be analyzed structurally, forcing human analysts to craft domain-specific heuristics manually",
            "Planning uses factored state representations and action schemas, enabling programs to derive good domain-independent heuristics automatically"
        ],
        "answer": (
            "To make forward or backward planning search efficient and optimal with A*, an admissible heuristic h(s) (which never overestimates goal distance) can be derived by defining an easier relaxed problem and taking its exact solution cost as h(s). "
            "Unlike classical search with opaque atomic states—which cannot be analyzed internally and thus require human-designed domain-specific heuristics—planning uses a factored representation for states and action schemas, "
            "allowing algorithms to inspect problem structure and generate domain-independent admissible heuristics automatically."
        ),
        "evidence": (
            "An admissible heuristic can be derived by defining a relaxed problem that is easier to solve. The exact cost of a solution to this easier problem then becomes the heuristic for the original problem.\n\n"
            "By definition, there is no way to analyze an atomic state, and thus it it requires some ingenuity by a human analyst to define good domain-specific heuristics for search problems with atomic states. "
            "Planning uses a factored representation for states and action schemas. That makes it possible to define good domain-independent heuristics and for programs to automatically apply a good domainindependent heuristic for a given problem."
        ),
        "evidence_clean": (
            "An admissible heuristic can be derived from the exact solution cost of an easier relaxed problem. "
            "Because atomic states cannot be analyzed structurally, they require human-crafted domain-specific heuristics; "
            "by contrast, planning's factored representation for states and action schemas enables programs to derive and apply domain-independent heuristics automatically."
        ),
        "must_not_claim": [
            "Do not claim that atomic states can be decomposed to synthesize domain-independent heuristics automatically.",
            "Do not claim that an admissible heuristic may overestimate the distance from state s to the goal."
        ],
        "page": 109,
        "question_type": "Vận dụng kiến thức",
        "reasoning_type": "practical_application",
        "difficulty": "hard",
        "language": "en",
        "source_file": "data/01_raw/02_giao-trinh/en/EN_TX_001_R17A1204 Artificial Intelligence.pdf",
    },
    {
        "id": "GOLD-02-006",
        "doc_id": "EN_TX_001_R17A1204_Artificial_Intelligence",
        "chunk_id": "EN_TX_001_R17A1204_Artificial_Intelligence_C000283",
        "relevant_chunk_ids": ["EN_TX_001_R17A1204_Artificial_Intelligence_C000283"],
        "document_title": "Artificial Intelligence (R17A1204 Lecture Notes)",
        "question": "Explain the Entropy and Information Gain formulas used to choose attribute tests in greedy decision tree learning.",
        "query_variants": [
            "How are uncertainty and expected uncertainty reduction mathematically defined when selecting the best split attribute in a decision tree?",
            "Why does decision tree learning measure entropy reduction via Information Gain?"
        ],
        "key_points": [
            "Greedy decision tree learning selects the attribute that moves closest to pure (all-positive or all-negative) leaf sets to minimize tree depth",
            "Entropy H(V) = -Σ_k P(v_k) log₂ P(v_k) measures uncertainty of a random variable (e.g., 1 bit for a fair coin flip)",
            "Information Gain Gain(A) = B(p/(p+n)) - Remainder(A) measures expected reduction in entropy after splitting on attribute A",
            "Remainder(A) = Σ_{k=1}^d ((p_k + n_k)/(p + n)) B(p_k / (p_k + n_k)) weights child entropies by subset proportions"
        ],
        "answer": (
            "Greedy decision tree learning aims to minimize tree depth by picking the attribute that best separates positive and negative examples. "
            "Uncertainty is measured by Entropy: H(V) = -Σ_k P(v_k) log₂ P(v_k) (for example, a fair coin flip has entropy 1 bit). "
            "Information Gain on attribute A measures the expected entropy reduction: Gain(A) = B(p/(p+n)) - Remainder(A), "
            "where Remainder(A) = Σ_{k=1}^d ((p_k + n_k)/(p + n)) B(p_k / (p_k + n_k)) is the weighted average entropy of the subsets created by testing A."
        ),
        "evidence": (
            "Entropy:\n\n"
            "\\[\nH (V) = \\sum_ {k} P (v _ {k}) \\log_ {2} \\frac {1}{P (v _ {k})} = - \\sum_ {k} P (v _ {k}) \\log_ {2} P (v _ {k}).\n\\]\n\n"
            "We can check that the entropy of a fair coin flip is indeed 1 bit:\n\n"
            "H(Fair) = −(0.5 log2 0.5 + 0.5 log2 0.5) = 1 .\n\n"
            "**The information gain** from the attribute INFORMATION GAIN test on A is the expected reduction in entropy:\n\n"
            "\\[\n\\begin{array}{l} G a i n (A) = B (\\frac {p}{p + n}) - R e m a i n d e r (A). \\\\ R e m a i n d e r (A) = \\sum_ {k = 1} ^ {d} \\frac {p _ {k} + n _ {k}}{p + n} B (\\frac {p _ {k}}{p _ {k} + n _ {k}}). \\end{array}\n\\]"
        ),
        "evidence_clean": (
            "Entropy H(V) = -Σ_k P(v_k) log₂ P(v_k) measures uncertainty (1 bit for a fair coin flip). "
            "Information Gain Gain(A) = B(p/(p+n)) - Remainder(A) measures expected entropy reduction, where Remainder(A) = Σ_{k=1}^d ((p_k+n_k)/(p+n)) B(p_k/(p_k+n_k))."
        ),
        "must_not_claim": [
            "Do not claim that greedy decision tree learning chooses the attribute with the smallest Information Gain.",
            "Do not claim that the entropy of a fair coin flip is 0 bits."
        ],
        "page": 139,
        "question_type": "Giải thích công thức, thuật toán",
        "reasoning_type": "formula_interpretation",
        "difficulty": "medium",
        "language": "en",
        "source_file": "data/01_raw/02_giao-trinh/en/EN_TX_001_R17A1204 Artificial Intelligence.pdf",
    },
    {
        "id": "GOLD-02-007",
        "doc_id": "VI_TX_002_Giao_trinh_TTNT_Tap_1",
        "chunk_id": "VI_TX_002_Giao_trinh_TTNT_Tap_1_C000016",
        "relevant_chunk_ids": [
            "VI_TX_002_Giao_trinh_TTNT_Tap_1_C000015",
            "VI_TX_002_Giao_trinh_TTNT_Tap_1_C000016"
        ],
        "document_title": "Giáo trình Trí tuệ Nhân tạo (Tập 1 - Xử lý Ngôn ngữ Tự nhiên)",
        "question": "Trong xử lý ngôn ngữ tự nhiên, nên vận dụng thuật toán tìm kiếm nào cho bài toán không dựa xác suất so với bài toán dựa xác suất?",
        "query_variants": [
            "Cách lựa chọn thuật toán tìm kiếm không gian trạng thái trong nhận dạng tiếng nói, phân tích cú pháp và dịch máy là gì?",
            "Vì sao bài toán NLP dựa xác suất dùng best-first, A* và quy hoạch động thay vì chỉ dùng depth-first search?"
        ],
        "key_points": [
            "Các bài toán NLP như nhận dạng tiếng nói, phân tích cú pháp và dịch máy đều gắn với tìm kiếm trong không gian trạng thái các giả định đầu ra",
            "Với bài toán không dựa xác suất (thường liên quan máy trạng thái), áp dụng các thuật toán đồ thị phổ biến như depth-first search",
            "Với bài toán dựa xác suất, áp dụng các giải thuật heuristic như best-first hoặc A* search kết hợp quy hoạch động để giảm khối lượng tính toán"
        ],
        "answer": (
            "Các tác vụ NLP như nhận dạng tiếng nói (tìm chuỗi âm), phân tích cú pháp (tìm cây cú pháp) và dịch máy (tìm giả định đầu ra) đều quy về tìm kiếm trong không gian trạng thái. "
            "Đối với bài toán không dựa xác suất—thường gắn với máy trạng thái—ta vận dụng các thuật toán duyệt đồ thị cơ bản như tìm kiếm theo chiều sâu (depth-first search). "
            "Ngược lại, với bài toán dựa xác suất, cần vận dụng các thuật toán tìm kiếm heuristic như best-first search hoặc A* search, đồng thời kết hợp quy hoạch động để giảm khối lượng tính toán."
        ),
        "evidence": (
            "Trong các bài toán không dựa xác suất, thường liên quan đến các máy trạng thái, chúng ta sử dụng các thuật toán phổ biến về đồ thị như **depth-first search**. "
            "Đối với các bài toán dựa xác suất, chúng ta thường sử dụng nhiều giải thuật heuristic như **best-first** hay **A\\* search**, và dựa vào các giải thuật quy hoạch động để giảm khối lượng tính toán."
        ),
        "evidence_clean": (
            "Trong các bài toán không dựa xác suất (thường liên quan máy trạng thái), ta sử dụng các thuật toán đồ thị phổ biến như depth-first search. "
            "Đối với các bài toán dựa xác suất, ta thường dùng các giải thuật heuristic như best-first hay A* search, kết hợp quy hoạch động để giảm khối lượng tính toán."
        ),
        "must_not_claim": [
            "Không khẳng định bài toán dựa xác suất trong NLP chỉ dùng tìm kiếm theo chiều sâu mà không cần heuristic hoặc quy hoạch động.",
            "Không khẳng định quy hoạch động làm tăng khối lượng tính toán thay vì giảm khối lượng tính toán."
        ],
        "page": 6,
        "question_type": "Vận dụng kiến thức",
        "reasoning_type": "practical_application",
        "difficulty": "medium",
        "language": "vi",
        "source_file": "data/01_raw/02_giao-trinh/vi/VI_TX_002_Giao trinh TTNT Tap 1.pdf",
    },
    {
        "id": "GOLD-02-008",
        "doc_id": "VI_TX_004_AI_for_Student_Tieng_Viet",
        "chunk_id": "VI_TX_004_AI_for_Student_Tieng_Viet_C000070",
        "relevant_chunk_ids": ["VI_TX_004_AI_for_Student_Tieng_Viet_C000070"],
        "document_title": "Trí tuệ Nhân tạo dành cho mọi người (AI for Everyone - Bản tiếng Việt)",
        "question": "Học có giám sát (Supervised Learning) được mô tả qua cơ chế ánh xạ đầu vào – đầu ra nào và có những ứng dụng tiêu biểu nào?",
        "query_variants": [
            "Các cặp Input – Output tiêu biểu minh họa cho học có giám sát là gì?",
            "Trình bày khái niệm học có giám sát và 4 ứng dụng phổ biến của nó trong thực tế."
        ],
        "key_points": [
            "Học có giám sát học ánh xạ từ đầu vào (Input) sang đầu ra (Output)",
            "Các ứng dụng điển hình gồm: Email → Thư rác? (bộ lọc thư rác), Âm thanh → Văn bản (nhận dạng giọng nói)",
            "Gồm thêm Tiếng Anh → Tiếng Việt (máy dịch) và Quảng cáo/thông tin người dùng → Nhấp chuột 0/1 (quảng cáo trực tuyến)",
            "Các tác vụ mà con người chỉ tốn khoảng 1 giây để suy nghĩ thường sớm muộn có thể tự động hóa bằng học có giám sát"
        ],
        "answer": (
            "Học có giám sát (Supervised Learning) là mô hình học ánh xạ từ dữ liệu đầu vào (Input) sang nhãn đầu ra (Output). "
            "Bốn ứng dụng tiêu biểu được nêu gồm: (1) Email → Thư rác? (bộ lọc thư rác); (2) Âm thanh → Văn bản (nhận dạng giọng nói); "
            "(3) Tiếng Anh → Tiếng Việt (máy dịch / machine translation); và (4) Quảng cáo cùng thông tin người dùng → Nhấp chuột 0/1 (quảng cáo trực tuyến). "
            "Quy tắc trực giác đi kèm là những việc con người chỉ cần khoảng 01 giây để suy nghĩ thì sớm muộn đều có thể tự động hóa."
        ),
        "evidence": (
            "HỌC CÓ GIÁM SÁT\n\n"
            "| Đầu vào (Input) | Đầu ra (Output) | Ứng dụng (Applications) |\n"
            "| --- | --- | --- |\n"
            "| Email | Thư rác? | Bộ lọc thư rác. |\n"
            "| Âm thanh | Văn bản | Nhận dạng giọng nói |\n"
            "| Tiếng Anh | Tiếng Việt | Máy dịch (Machine translation) |\n"
            "| Q/C, thông tin người dùng | Nhấp chuột? (0/1) | Quảng cáo online |"
        ),
        "evidence_clean": (
            "Học có giám sát ánh xạ Đầu vào (Input) sang Đầu ra (Output), minh họa qua 4 ứng dụng: "
            "Email → Thư rác? (Bộ lọc thư rác), Âm thanh → Văn bản (Nhận dạng giọng nói), "
            "Tiếng Anh → Tiếng Việt (Máy dịch), và Quảng cáo/thông tin người dùng → Nhấp chuột 0/1 (Quảng cáo online)."
        ),
        "must_not_claim": [
            "Không khẳng định học có giám sát không cần đầu ra (Output) gắn nhãn.",
            "Không khẳng định các bài toán suy nghĩ phức tạp kéo dài nhiều giờ đều dễ tự động hóa như tác vụ 1 giây."
        ],
        "page": 56,
        "question_type": "Định nghĩa, khái niệm",
        "reasoning_type": "conceptual_taxonomy",
        "difficulty": "easy",
        "language": "vi",
        "source_file": "data/01_raw/02_giao-trinh/vi/VI_TX_004_AI for Student Tieng Viet.pdf",
    },
    {
        "id": "GOLD-02-009",
        "doc_id": "VI_TX_006_Machine_Learning_Andrew_Ng",
        "chunk_id": "VI_TX_006_Machine_Learning_Andrew_Ng_C000091",
        "relevant_chunk_ids": [
            "VI_TX_006_Machine_Learning_Andrew_Ng_C000091",
            "VI_TX_006_Machine_Learning_Andrew_Ng_C000092"
        ],
        "document_title": "Machine Learning Yearning (Andrew Ng - Bản dịch tiếng Việt)",
        "question": "Hãy so sánh ba kỹ thuật giảm phương sai (thêm dữ liệu huấn luyện, điều chuẩn, dừng sớm) về độ tin cậy và ảnh hưởng đến độ chệch (bias).",
        "query_variants": [
            "Khi mô hình học máy bị phương sai lớn, ba kỹ thuật xử lý khác nhau thế nào về tác động lên độ chệch?",
            "So sánh thêm dữ liệu huấn luyện, điều chuẩn L1/L2/dropout và dừng sớm trong giảm variance."
        ],
        "key_points": [
            "Thêm dữ liệu huấn luyện là cách đơn giản và đáng tin cậy nhất để giảm phương sai nếu lấy được nhiều dữ liệu hơn và đủ năng lực tính toán",
            "Thêm điều chuẩn (L2, L1, dropout) giúp giảm phương sai nhưng đồng thời làm tăng độ chệch (bias)",
            "Dừng sớm quá trình hạ gradient dựa trên lỗi tập phát triển cũng giảm phương sai nhưng làm tăng độ chệch, hoạt động tương tự kỹ thuật điều chuẩn"
        ],
        "answer": (
            "Khi thuật toán học máy gặp phương sai lớn, ba kỹ thuật khắc phục có đặc điểm và sự đánh đổi khác nhau: "
            "(1) Thêm dữ liệu huấn luyện là giải pháp đơn giản và đáng tin cậy nhất miễn là thu thập được lượng dữ liệu lớn hơn đáng kể và đủ tài nguyên tính toán; "
            "(2) Thêm điều chuẩn (L1, L2, dropout) làm giảm phương sai nhưng đi kèm đánh đổi là làm tăng độ chệch; "
            "(3) Dừng sớm (early stopping) dựa theo lỗi trên tập phát triển cũng làm giảm phương sai và tăng độ chệch tương tự điều chuẩn."
        ),
        "evidence": (
            "**Thêm dữ liệu huấn luyện: Đây là cách đơn giản và đáng tin cậy nhất để giảm phương sai, miễn là bạn có thể lấy dữ liệu nhiều hơn đáng kể và đủ năng lực tính toán để xử lý dữ liệu.**\n\n"
            "**Thêm điều chuẩn (điều chuẩn L2, điều chuẩn L1, dropout): Kỹ thuật này làm giảm phương sai nhưng cũng làm tăng độ chệch.**\n\n"
            "**Thêm kỹ thuật dừng sớm (nghĩa là dừng sớm quá trình hạ gradient, dựa vào lỗi trên tập phát triển): Kỹ thuật này giúp giảm phương sai nhưng làm tăng độ chệch. "
            "Kỹ thuật dừng sớm hoạt động rất giống các phương pháp điều chuẩn và một số tác giả cũng coi nó là một kỹ thuật điều chuẩn.**"
        ),
        "evidence_clean": (
            "Thêm dữ liệu huấn luyện là cách đơn giản và đáng tin cậy nhất để giảm phương sai nếu có đủ dữ liệu và năng lực tính toán. "
            "Điều chuẩn (L2, L1, dropout) và dừng sớm (dựa vào lỗi tập phát triển) đều làm giảm phương sai nhưng làm tăng độ chệch."
        ),
        "must_not_claim": [
            "Không khẳng định điều chuẩn L1/L2 hay dừng sớm giúp giảm đồng thời cả phương sai lẫn độ chệch.",
            "Không khẳng định dừng sớm là giải pháp đáng tin cậy hơn việc thêm dữ liệu huấn luyện khi dữ liệu và tính toán cho phép."
        ],
        "page": 49,
        "question_type": "So sánh các phương pháp",
        "reasoning_type": "method_comparison",
        "difficulty": "medium",
        "language": "vi",
        "source_file": "data/01_raw/02_giao-trinh/vi/VI_TX_006_Machine Learning Andrew Ng.pdf",
    },
    {
        "id": "GOLD-02-010",
        "doc_id": "VI_TX_010_Machine_Learning_co_ban",
        "chunk_id": "VI_TX_010_Machine_Learning_co_ban_C000178",
        "relevant_chunk_ids": [
            "VI_TX_010_Machine_Learning_co_ban_C000177",
            "VI_TX_010_Machine_Learning_co_ban_C000178"
        ],
        "document_title": "Machine Learning cơ bản (Vũ Hữu Tiệp)",
        "question": "Điểm khác biệt lớn nhất giữa hai phương pháp ước lượng tham số mô hình MLE (Maximum Likelihood) và MAP (Maximum A Posteriori) là gì?",
        "query_variants": [
            "So sánh hàm mục tiêu của MLE và MAP trong ước lượng tham số θ.",
            "Vai trò của phân phối tiên nghiệm trong ước lượng hậu nghiệm cực đại khác gì so với ước lượng hợp lý cực đại?"
        ],
        "key_points": [
            "Khác biệt lớn nhất là hàm mục tiêu của MAP có thêm thành phần phân phối của tham số p(θ), trong khi MLE chỉ tối đa hóa hàm hợp lý",
            "p(θ) biểu diễn thông tin biết trước về tham số θ và được gọi là phân phối tiên nghiệm (prior)",
            "Xác suất hậu nghiệm tỉ lệ thuận với tích của hàm hợp lý và phân phối tiên nghiệm"
        ],
        "answer": (
            "Điểm khác biệt lớn nhất giữa ước lượng hợp lý cực đại (MLE) và ước lượng hậu nghiệm cực đại (MAP) nằm ở hàm mục tiêu: "
            "MAP bổ sung thêm thành phần p(θ) bên cạnh hàm hợp lý. Trong đó, p(θ) thể hiện tri thức có sẵn về tham số θ—gọi là phân phối tiên nghiệm (prior)—"
            "và xác suất hậu nghiệm tỉ lệ thuận với tích của hàm hợp lý với phân phối tiên nghiệm này."
        ),
        "evidence": (
            "Như vậy, điểm khác biệt lớn nhất giữa hai bài toán tối ưu MLE và MAP là việc hàm mục tiêu của MAP có thêm $p ( \\theta )$ , tức phân phối của θ. "
            "Phân phối này chính là những thông tin biết trước về θ và được gọi là tiên nghiệm (prior). "
            "Ta kết luận rằng hậu nghiệm tỉ lệ thuận với tích của hàm hợp lý và tiên nghiệm."
        ),
        "evidence_clean": (
            "Điểm khác biệt lớn nhất giữa hai bài toán tối ưu MLE và MAP là hàm mục tiêu của MAP có thêm p(θ)—phân phối tiên nghiệm (prior) biểu diễn thông tin biết trước về tham số θ; "
            "hậu nghiệm tỉ lệ thuận với tích của hàm hợp lý và tiên nghiệm."
        ),
        "must_not_claim": [
            "Không khẳng định MLE cũng sử dụng phân phối tiên nghiệm p(θ) như MAP.",
            "Không khẳng định hậu nghiệm tỉ lệ nghịch với tích của hàm hợp lý và tiên nghiệm."
        ],
        "page": 74,
        "question_type": "So sánh các phương pháp",
        "reasoning_type": "method_comparison",
        "difficulty": "medium",
        "language": "vi",
        "source_file": "data/01_raw/02_giao-trinh/vi/VI_TX_010_Machine Learning co ban.pdf",
    },
    {
        "id": "GOLD-02-011",
        "doc_id": "VI_TX_010_Machine_Learning_co_ban",
        "chunk_id": "VI_TX_010_Machine_Learning_co_ban_C000324",
        "relevant_chunk_ids": [
            "VI_TX_010_Machine_Learning_co_ban_C000324",
            "VI_TX_010_Machine_Learning_co_ban_C000325"
        ],
        "document_title": "Machine Learning cơ bản (Vũ Hữu Tiệp)",
        "question": "Thuật toán phân cụm K-means hoạt động theo trình tự các bước nào từ khởi tạo tâm cụm đến khi dừng?",
        "query_variants": [
            "Trình bày 5 bước lặp của thuật toán phân cụm K-means cùng điều kiện dừng.",
            "Cách K-means gán nhãn dữ liệu và cập nhật lại ma trận tâm cụm qua mỗi vòng lặp là gì?"
        ],
        "key_points": [
            "Đầu vào gồm ma trận dữ liệu X ∈ R^{d×N} và số cụm K < N; đầu ra là ma trận tâm cụm M và ma trận nhãn Y",
            "Bước 1: Chọn K điểm bất kỳ trong tập huấn luyện làm các tâm cụm ban đầu",
            "Bước 2: Phân mỗi điểm dữ liệu vào cụm có tâm gần nó nhất",
            "Bước 3: Dừng thuật toán nếu việc phân cụm ở bước 2 không thay đổi so với vòng lặp trước",
            "Bước 4–5: Cập nhật mỗi tâm cụm bằng trung bình cộng các điểm được gán vào cụm đó rồi quay lại bước 2"
        ],
        "answer": (
            "Với đầu vào là ma trận dữ liệu X ∈ R^{d×N} và số cụm K < N, thuật toán phân cụm K-means thực hiện lặp qua 5 bước để tìm ma trận tâm cụm M và ma trận nhãn Y: "
            "(1) Chọn K điểm bất kỳ trong tập huấn luyện làm tâm cụm khởi tạo; "
            "(2) Gán mỗi điểm dữ liệu vào cụm có tâm gần nhất; "
            "(3) Kiểm tra điều kiện dừng—nếu kết quả phân cụm không đổi so với vòng lặp trước thì kết thúc; "
            "(4) Cập nhật từng tâm cụm bằng trung bình cộng của tất cả điểm vừa được gán vào cụm đó; "
            "(5) Quay lại bước 2 để lặp tiếp."
        ),
        "evidence": (
            "1. Chọn K điểm bất kỳ trong tập huấn luyện làm các tâm cụm ban đầu.\n\n"
            "2. Phân mỗi điểm dữ liệu vào cụm có tâm gần nó nhất.\n\n"
            "3. Nếu việc phân cụm dữ liệu vào từng cụm ở bước 2 không thay đổi so với vòng lặp trước nó thì dừng thuật toán.\n\n"
            "4. Cập nhật tâm cụm bằng cách lấy trung bình cộng của các điểm đã được gán vào cụm đó sau bước 2.\n\n"
            "5. Quay lại bước 2."
        ),
        "evidence_clean": (
            "1. Chọn K điểm bất kỳ làm tâm cụm ban đầu. 2. Gán mỗi điểm dữ liệu vào cụm có tâm gần nhất. "
            "3. Nếu việc phân cụm không đổi so với vòng lặp trước thì dừng. 4. Cập nhật tâm cụm bằng trung bình cộng các điểm trong cụm. 5. Quay lại bước 2."
        ),
        "must_not_claim": [
            "Không khẳng định tâm cụm mới được cập nhật bằng giá trị trung vị (median) thay vì trung bình cộng trong K-means chuẩn.",
            "Không khẳng định thuật toán dừng ngay sau 1 lần gán điểm bất kể nhãn có thay đổi hay không."
        ],
        "page": 132,
        "question_type": "Nguyên lý hoạt động",
        "reasoning_type": "algorithm_steps",
        "difficulty": "medium",
        "language": "vi",
        "source_file": "data/01_raw/02_giao-trinh/vi/VI_TX_010_Machine Learning co ban.pdf",
    },
    {
        "id": "GOLD-02-012",
        "doc_id": "VI_TX_010_Machine_Learning_co_ban",
        "chunk_id": "VI_TX_010_Machine_Learning_co_ban_C000523",
        "relevant_chunk_ids": ["VI_TX_010_Machine_Learning_co_ban_C000523"],
        "document_title": "Machine Learning cơ bản (Vũ Hữu Tiệp)",
        "question": "Giải thích công thức tính đầu ra của một tầng trong mạng nơ-ron đa tầng a^(l) = f^(l)(W^(l)T a^(l-1) + b^(l)) và vì sao hàm kích hoạt f^(l) phải là hàm phi tuyến.",
        "query_variants": [
            "Điều gì xảy ra nếu hàm kích hoạt tại một tầng của mạng nơ-ron đa tầng là hàm tuyến tính?",
            "Tại sao các tầng ẩn trong mạng nơ-ron truyền thẳng không thể rút gọn thành một phép biến đổi duy nhất khi sử dụng hàm kích hoạt phù hợp?"
        ],
        "key_points": [
            "Với mọi tầng trừ tầng đầu vào, đầu ra a^(l) được tính bằng phép biến đổi affine W^(l)T a^(l-1) + b^(l) rồi đi qua hàm kích hoạt f^(l)",
            "Hàm kích hoạt thường tác động độc lập lên từng phần tử (element-wise) của vector/ma trận đầu vào",
            "f^(l) bắt buộc phải phi tuyến vì hợp của các hàm tuyến tính vẫn chỉ là một hàm tuyến tính, khiến hai tầng liên tiếp có thể rút gọn thành một tầng duy nhất"
        ],
        "answer": (
            "Trong mạng nơ-ron đa tầng (MLP), đầu ra tại mỗi tầng l (trừ tầng đầu vào) được tính theo công thức "
            "a^(l) = f^(l)(W^(l)T a^(l-1) + b^(l)), trong đó phép biến đổi tuyến tính kết hợp độ lệch được đưa qua hàm kích hoạt f^(l) áp dụng lên từng phần tử. "
            "Hàm kích hoạt f^(l) phải là hàm phi tuyến, bởi nếu dùng hàm tuyến tính thì tầng hiện tại và tầng kế tiếp có thể rút gọn thành một tầng duy nhất do hợp của các hàm tuyến tính vẫn là một hàm tuyến tính."
        ),
        "evidence": (
            "\\[\n\\mathbf {a} ^ {(l)} = f ^ {(l)} (\\mathbf {W} ^ {(l) T} \\mathbf {a} ^ {(l - 1)} + \\mathbf {b} ^ {(l)}).\\tag{16.7}\n\\]\n\n"
            "Trong đó $f ^ { ( l ) } ( . )$ là một hàm kích hoạt phi tuyến. Nếu hàm kích hoạt tại một tầng là một hàm tuyến tính, "
            "tầng này và tầng tiếp theo có thể rút gọn thành một tầng vì hợp của các hàm tuyến tính là một hàm tuyến tính."
        ),
        "evidence_clean": (
            "a^(l) = f^(l)(W^(l)T a^(l-1) + b^(l)), với f^(l) là hàm kích hoạt phi tuyến áp dụng theo từng phần tử. "
            "Nếu f^(l) tuyến tính thì hai tầng liên tiếp có thể rút gọn thành một tầng vì hợp của các hàm tuyến tính vẫn là một hàm tuyến tính."
        ),
        "must_not_claim": [
            "Không khẳng định công thức (16.7) áp dụng cho cả tầng đầu vào (input layer).",
            "Không khẳng định hợp của hai hàm tuyến tính tạo ra hàm phi tuyến."
        ],
        "page": 218,
        "question_type": "Giải thích công thức, thuật toán",
        "reasoning_type": "formula_interpretation",
        "difficulty": "medium",
        "language": "vi",
        "source_file": "data/01_raw/02_giao-trinh/vi/VI_TX_010_Machine Learning co ban.pdf",
    },
]


def load_chunks() -> dict[str, dict]:
    chunks: dict[str, dict] = {}
    with CHUNKS_PATH.open("r", encoding="utf-8") as f:
        for line in f:
            row = json.loads(line)
            chunks[row["chunk_id"]] = row
    return chunks


def enrich_from_chunks(items: list[dict], chunks_dict: dict[str, dict]) -> list[dict]:
    enriched: list[dict] = []
    for item in items:
        cid = item["chunk_id"]
        c = chunks_dict[cid]
        rec = dict(item)
        rec["parent_id"] = c["parent_id"]
        rec["section_path"] = c.get("section_path", [])
        rec["relevant_chunk_ids"] = [cid] + [r for r in item["relevant_chunk_ids"] if r != cid]
        enriched.append(rec)
    return enriched


def validate_dataset(
    items: list[dict],
    expected_prefix: str,
    expected_count: int,
    chunks_dict: dict[str, dict],
    verify_pdf: bool = False,
) -> None:
    assert len(items) == expected_count, f"{expected_prefix}: expected {expected_count} items, got {len(items)}"
    seen_ids: set[str] = set()
    seen_questions: set[str] = set()
    seen_chunks: set[str] = set()

    readers: dict[str, object] = {}
    if verify_pdf:
        from pypdf import PdfReader

    for idx, item in enumerate(items, start=1):
        expected_id = f"{expected_prefix}-{idx:03d}"
        assert item.get("id") == expected_id, f"Expected id {expected_id}, got {item.get('id')}"
        assert item["id"] not in seen_ids, f"Duplicate id {item['id']}"
        seen_ids.add(item["id"])

        for field in REQUIRED_FIELDS:
            assert field in item, f"{expected_id}: missing field {field}"
            val = item[field]
            if isinstance(val, str):
                assert val.strip(), f"{expected_id}: empty string field {field}"

        q_norm = " ".join(item["question"].lower().split())
        assert q_norm not in seen_questions, f"{expected_id}: duplicate question"
        seen_questions.add(q_norm)

        assert item["chunk_id"] not in seen_chunks, f"{expected_id}: duplicate chunk_id {item['chunk_id']}"
        seen_chunks.add(item["chunk_id"])

        assert item["question_type"] in ALLOWED_TYPES, f"{expected_id}: invalid question_type {item['question_type']}"
        assert item["reasoning_type"] in ALLOWED_REASONING_TYPES, f"{expected_id}: invalid reasoning_type {item['reasoning_type']}"
        assert item["difficulty"] in ALLOWED_DIFFICULTIES, f"{expected_id}: invalid difficulty {item['difficulty']}"
        assert item["language"] in ALLOWED_LANGUAGES, f"{expected_id}: invalid language {item['language']}"
        assert isinstance(item["query_variants"], list) and len(item["query_variants"]) >= 2, f"{expected_id}: need >=2 query_variants"
        assert isinstance(item["key_points"], list) and len(item["key_points"]) >= 3, f"{expected_id}: need >=3 key_points"
        assert isinstance(item["must_not_claim"], list) and len(item["must_not_claim"]) >= 2, f"{expected_id}: need >=2 must_not_claim"
        assert isinstance(item["section_path"], list) and len(item["section_path"]) >= 1, f"{expected_id}: need non-empty section_path"

        cid = item["chunk_id"]
        assert cid in chunks_dict, f"{expected_id}: chunk_id {cid} not in chunks.jsonl"
        chunk = chunks_dict[cid]
        assert chunk["doc_id"] == item["doc_id"], f"{expected_id}: doc_id mismatch ({item['doc_id']} != {chunk['doc_id']})"
        assert chunk["parent_id"] == item["parent_id"], f"{expected_id}: parent_id mismatch"
        assert chunk.get("section_path", []) == item["section_path"], f"{expected_id}: section_path mismatch"
        assert item["evidence"] in chunk["text"], f"{expected_id}: evidence is not an exact substring of chunk {cid}"

        rel_ids = item["relevant_chunk_ids"]
        assert isinstance(rel_ids, list) and len(rel_ids) >= 1 and rel_ids[0] == cid, (
            f"{expected_id}: relevant_chunk_ids must start with primary chunk_id"
        )
        assert len(rel_ids) == len(set(rel_ids)), f"{expected_id}: duplicate entries in relevant_chunk_ids"
        for rcid in rel_ids:
            assert rcid in chunks_dict, f"{expected_id}: relevant chunk {rcid} missing in chunks.jsonl"
            assert chunks_dict[rcid]["doc_id"] == item["doc_id"], f"{expected_id}: relevant chunk {rcid} doc_id mismatch"

        p = item["page"]
        assert isinstance(p, int) and chunk["page_start"] + 1 <= p <= chunk["page_end"] + 1, (
            f"{expected_id}: page {p} outside chunk range [{chunk['page_start']+1}, {chunk['page_end']+1}]"
        )

        pdf_path = ROOT / item["source_file"]
        assert pdf_path.exists(), f"{expected_id}: missing source PDF {pdf_path}"

        if verify_pdf:
            rel = item["source_file"]
            if rel not in readers:
                readers[rel] = PdfReader(str(pdf_path))
            reader = readers[rel]
            assert 1 <= p <= len(reader.pages), f"{expected_id}: page {p} > PDF page count {len(reader.pages)}"


def write_jsonl(path: Path, items: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as f:
        for item in items:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify-pdf", action="store_true", help="Also verify PDF page bounds via pypdf")
    parser.add_argument("--validate-only", action="store_true", help="Validate existing JSONL files instead of writing")
    args = parser.parse_args()

    chunks_dict = load_chunks()
    print(f"Loaded {len(chunks_dict)} chunks from {CHUNKS_PATH}")

    if args.validate_only:
        gold_01 = [json.loads(line) for line in (OUT_DIR / "01_sach.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
        gold_02 = [json.loads(line) for line in (OUT_DIR / "02_giao-trinh.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    else:
        gold_01 = enrich_from_chunks(GOLD_01, chunks_dict)
        gold_02 = enrich_from_chunks(GOLD_02, chunks_dict)

    validate_dataset(gold_01, "GOLD-01", 18, chunks_dict, verify_pdf=args.verify_pdf)
    validate_dataset(gold_02, "GOLD-02", 12, chunks_dict, verify_pdf=args.verify_pdf)

    all_items = gold_01 + gold_02
    langs = Counter(x["language"] for x in all_items)
    types = Counter(x["question_type"] for x in all_items)
    reasons = Counter(x["reasoning_type"] for x in all_items)
    diffs = Counter(x["difficulty"] for x in all_items)
    assert langs["vi"] == 15 and langs["en"] == 15, f"Language balance error: {dict(langs)}"

    if not args.validate_only:
        write_jsonl(OUT_DIR / "01_sach.jsonl", gold_01)
        write_jsonl(OUT_DIR / "02_giao-trinh.jsonl", gold_02)
        print(f"Wrote {len(gold_01)} items -> {OUT_DIR / '01_sach.jsonl'}")
        print(f"Wrote {len(gold_02)} items -> {OUT_DIR / '02_giao-trinh.jsonl'}")

    print("QA SUMMARY:")
    print("  Total items    :", len(all_items))
    print("  Languages      :", dict(langs))
    print("  Types          :", dict(types))
    print("  Reasoning types:", dict(reasons))
    print("  Difficulty     :", dict(diffs))
    print("ALL CHECKS PASSED 100%!")


if __name__ == "__main__":
    main()
