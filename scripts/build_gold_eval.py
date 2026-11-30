import json
import os
from pathlib import Path

# Load all chunks into a dictionary for instant verification
print("Loading chunks.jsonl...")
chunks_dict = {}
with open("data/chunked/chunks.jsonl", "r", encoding="utf-8") as f:
    for line in f:
        c = json.loads(line)
        chunks_dict[c["chunk_id"]] = c

print(f"Loaded {len(chunks_dict)} chunks.")

# Define 10 items for 08_tai-lieu-huong-dan-guides (5 VI, 5 EN)
gold_08 = [
    {
        "id": "GOLD-08-001",
        "doc_id": "EN_GD_001_Tutorial_on_DNN_Intelligent_Systems",
        "chunk_id": "EN_GD_001_Tutorial_on_DNN_Intelligent_Systems_C000008",
        "question": "Quy trình các bước thực hiện thuật toán Phân kỳ Tương phản (Contrastive Divergence - CD) để huấn luyện máy Boltzmann hạn chế (RBM) diễn ra như thế nào?",
        "answer": "Quy trình Contrastive Divergence (CD) huấn luyện RBM bao gồm các bước: (1) Tính tích trạng thái ban đầu giữa tầng quan sát và tầng ẩn, ký hiệu là <v_i h_j>^0. (2) Tái tạo lại tầng quan sát từ tầng ẩn thông qua hàm sigmoid: p(v_i = 1 | h) = sig(a_i + sum_j h_j w_{i,j}), bước này ký hiệu là <h_j v_i>^0. (3) Tính trạng thái mới của tầng ẩn dựa trên dữ liệu vừa tái tạo, ký hiệu là <v_i h_j>^1 tại thời điểm t = 1. (4) Cập nhật các trọng số w_{ij} và độ lệch (biases a_i, b_j) theo công thức: Delta w_{ij} = epsilon * (<v_i h_j>^0 - <v_i h_j>^1), Delta a_i = epsilon * (v_i^0 - v_i^1), Delta b_j = epsilon * (h_j^0 - h_j^1).",
        "evidence": "Learning in a RBM is achieved by the Contrastive Divergence (CD) algorithm, see Fig. 3 [12]. The first step of the CD algorithm is $\\langle v _ { i } h _ { j } \\rangle ^ { 0 }$ , as shown above. The next step is the “reconstruction” of the visible layer by\n\n\\[\np (v _ {i} = 1 | \\vec {h}) = \\mathrm{sig} \\left(a _ {i} + \\sum_ {j} h _ {j} w _ {i, j}\\right),\\tag{3}\n\\]\n\ni.e., hidden to visible. This step is denoted as $\\langle h _ { j } v _ { i } \\rangle ^ { 0 }$ . The new state of the hidden layer is obtained using the result of the reconstruction as the input data, and this step is denoted as $\\langle v _ { i } h _ { j } \\rangle ^ { 1 } ;$ ; at time $t   =   1$ . Finally, the weights and biases are adjusted in the following way [12]:\n\n\\[\n\\Delta w _ {i j} = \\varepsilon \\left(\\langle v _ {i} h _ {j} \\rangle^ {0} - \\langle v _ {i} h _ {j} \\rangle^ {1}\\right);\\tag{4}\n\\]\n\n\\[\n\\Delta a _ {i} = \\varepsilon \\left(v _ {i} ^ {0} - v _ {i} ^ {1}\\right);\\tag{5}\n\\]\n\n\\[\n\\Delta b _ {j} = \\varepsilon \\left(h _ {j} ^ {0} - h _ {j} ^ {1}\\right);\\tag{6}\n\\]",
        "page": 4,
        "question_type": "Quy trình thực hiện một công việc",
        "language": "vi",
        "source_file": "data/01_raw/08_tai-lieu-huong-dan-guides/en/EN_GD_001_Tutorial on DNN Intelligent Systems.pdf"
    },
    {
        "id": "GOLD-08-002",
        "doc_id": "EN_GD_002_Deep_Learning_Tutorial_Polson",
        "chunk_id": "EN_GD_002_Deep_Learning_Tutorial_Polson_C000008",
        "question": "How does deep learning differ from classical regression in terms of neural network architecture, and how do gradient descent estimates compare with standard OLS algorithms?",
        "answer": "Regression can be viewed simply as a neural network that is wide and shallow, whereas the fundamental insight of deep learning (DL) is utilizing a deep and shallow neural network architecture. When fitting linear models using gradient descent with iterative updates based on computed gradients, the coefficients found by gradient descent are very close to those obtained by standard ordinary least squares (OLS) estimation.",
        "evidence": "Regression is simply a neural network which is wide and shallow. The insight of DL is that you use a deep and shallow neural network. Let’s look at a simple example and fit a linear regression model to iris dataset.",
        "page": 3,
        "question_type": "So sánh các kỹ thuật hoặc cách tiếp cận",
        "language": "en",
        "source_file": "data/01_raw/08_tai-lieu-huong-dan-guides/en/EN_GD_002_Deep Learning Tutorial Polson.pdf"
    },
    {
        "id": "GOLD-08-003",
        "doc_id": "EN_GD_003_DL_for_Human_Activity_Recognition",
        "chunk_id": "EN_GD_003_DL_for_Human_Activity_Recognition_C000003",
        "question": "Trong bài toán nhận dạng hoạt động người từ cảm biến quán tính đeo (wearable inertial sensors), phương pháp tiếp cận đã chuyển dịch như thế nào so với kỹ thuật truyền thống?",
        "answer": "Các hệ thống nhận dạng hoạt động hiện đại đã chuyển dịch hoàn toàn từ việc trích xuất đặc trưng thủ công (feature engineering) sang áp dụng các phương pháp học sâu đầu-cuối (end-to-end deep learning). Đồng thời, các quy chuẩn thực hành tốt nhất về thiết lập thực nghiệm, chuẩn bị tập dữ liệu và đánh giá kiểm định mô hình cũng đã phát triển tương ứng.",
        "evidence": "Activity recognition systems that are capable of estimating human activities from wearable inertial sensors have come a long way in the past decades. Not only have state-of-the-art methods moved away from feature engineering and have fully adopted end-to-end deep learning approaches, best practices for setting up experiments, preparing datasets, and validating activity recognition approaches have similarly evolved.",
        "page": 1,
        "question_type": "Hướng dẫn sử dụng phương pháp hoặc công cụ",
        "language": "vi",
        "source_file": "data/01_raw/08_tai-lieu-huong-dan-guides/en/EN_GD_003_DL for Human Activity Recognition.pdf"
    },
    {
        "id": "GOLD-08-004",
        "doc_id": "EN_GD_004_Intro_to_Deep_Reinforcement_Learning",
        "chunk_id": "EN_GD_004_Intro_to_Deep_Reinforcement_Learning_C000018",
        "question": "In reinforcement learning, how is the action-value function Q_pi(s_t, a_t) formulated in terms of state transition dynamics, immediate rewards, and the subsequent state value?",
        "answer": "When an agent selects action a_t in state s_t, it transitions to a next state s_{t+1} with probability given by the transition model p(s_{t+1}, r_{t+1} | s_t, a_t), receiving reward r_{t+1}. The action-value Q_pi(s_t, a_t) represents the expected return from taking that action, which can be expressed in terms of next state-values as the weighted average over all possible transitions and subsequent trajectories.",
        "evidence": "When the agent selects an action $a _ { t }$ in state $s _ { t } ,$ it transitions to a next state $s _ { t + 1 }$ with a probability described by the transition model $p ( s _ { t + 1 } , r _ { t + 1 } | s _ { t } , a _ { t } )$ . Each transition is associated with a reward $r _ { t + 1 } ,$ , and the subsequent trajectory depends on the next state. The action-value $Q _ { \\pi } ( s _ { t } , a _ { t } )$ is the weighted averag",
        "page": 6,
        "question_type": "Giải thích kiến thức chuyên ngành",
        "language": "en",
        "source_file": "data/01_raw/08_tai-lieu-huong-dan-guides/en/EN_GD_004_Intro to Deep Reinforcement Learning.pdf"
    },
    {
        "id": "GOLD-08-005",
        "doc_id": "EN_GD_005_Introduction_to_Reinforcement_Learning",
        "chunk_id": "EN_GD_005_Introduction_to_Reinforcement_Learning_C000006",
        "question": "Hãy so sánh sự khác nhau giữa chính sách ngẫu nhiên (stochastic policy) và chính sách tất định (deterministic policy) trong học tăng cường.",
        "answer": "Trong học tăng cường, chính sách ngẫu nhiên (stochastic policy) lấy mẫu hành động dựa trên phân phối xác suất của các hành động được định nghĩa bởi chính sách tại trạng thái đó. Ngược lại, chính sách tất định (deterministic policy, pi(s) = a) ánh xạ trực tiếp một trạng thái tới một hành động cụ thể cố định và không chứa yếu tố ngẫu nhiên.",
        "evidence": "samples actions based on the probabilities defined by the policy. On the other hand, A deterministic policy $( \\pi ( s ) = a )$ directly maps a state to a specific action. For a given state, the action taken is fixed and does not involve any randomne",
        "page": 2,
        "question_type": "So sánh các kỹ thuật hoặc cách tiếp cận",
        "language": "vi",
        "source_file": "data/01_raw/08_tai-lieu-huong-dan-guides/en/EN_GD_005_Introduction to Reinforcement Learning.pdf"
    },
    {
        "id": "GOLD-08-006",
        "doc_id": "EN_GD_006_Tutorial_on_Multi-Task_Learning",
        "chunk_id": "EN_GD_006_Tutorial_on_Multi-Task_Learning_C000004",
        "question": "How do Graph Neural Networks (GNNs) differ from traditional neural networks (such as CNNs) in handling input data dimensionality and structure?",
        "answer": "Unlike traditional neural networks that require rigidly structured inputs with fixed dimensions (e.g., a CNN for MNIST requiring exactly 28x28 pixel inputs conforming to fixed input layer neurons), Graph Neural Networks (GNNs) do not impose strict structural requirements. The number of vertices and edges can vary across input graphs, enabling GNNs to handle unstructured, non-Euclidean data where entities and relationships are flexibly represented.",
        "evidence": "Uniquely, the graphs fed into a GNN (during training and evaluation) **do not have strict structural requirements** per se; the number of vertices and edges between input graphs can change. In this way, GNNs can handle unstructured, non-Euclidean data [7], a property which makes them valuable in problem domains where graph data is abundant. Conversely, NN-based algorithms are typically required to operate on structured inputs with strictly defined dimensions. For example, a CNN built to classify over the MNIST dataset must have an input layer of 28 × 28 neurons, and all subsequent input images must be 28 × 28 pixels in size to conform to this strict dimensionality requirement [50].",
        "page": 3,
        "question_type": "So sánh các kỹ thuật hoặc cách tiếp cận",
        "language": "en",
        "source_file": "data/01_raw/08_tai-lieu-huong-dan-guides/en/EN_GD_006_Tutorial on Multi-Task Learning.pdf"
    },
    {
        "id": "GOLD-08-007",
        "doc_id": "EN_GD_008_Tutorial_on_Diffusion_Models",
        "chunk_id": "EN_GD_008_Tutorial_on_Diffusion_Models_C000008",
        "question": "Những hạn chế cố hữu nào của các mô hình ngôn ngữ lớn (LLM) dẫn đến điều kiện cần phải áp dụng khung kiến trúc Tạo sinh Tăng cường Truy xuất (RAG)?",
        "answer": "Mặc dù có nhiều tiến bộ trong tiền huấn luyện và tinh chỉnh, các mô hình ngôn ngữ lớn (LLM) như ChatGPT và Gemini vẫn đối mặt với các thách thức cố hữu không thể giải quyết đơn thuần bằng việc huấn luyện: (1) Giới hạn tri thức theo thời gian (temporal cutoff khiến kiến thức bị lỗi thời), (2) Khó khăn trong lập luận và tính toán toán học phức tạp, và (3) Hiện tượng ảo giác (hallucinations - tạo ra thông tin nghe có vẻ hợp lý nhưng sai lệch thực tế). Để khắc phục các hạn chế này và truy cập dữ liệu bên ngoài thời gian thực mà không cần tái huấn luyện tốn kém, khung kiến trúc RAG được áp dụng.",
        "evidence": "Despite advancements in training, tuning, and alignment techniques, large language models (LLMs) like ChatGPT and Gemini face inherent challenges that cannot be addressed by training alone. One significant issue is the temporal limitation of their knowledge base. This knowledge cutoff renders the model’s information outdated. LLMs also struggle with complex mathematical tasks. When prompted to perform arithmetic operations, models may provide incorrect results as they attempt to predict the next token rather than execute precise calculations. Furthermore, LLMs are prone to hallucinations, generating plausible but incorrect information. To overcome these limitations, integrating external data sources and applications at inference time proves essential. Retrieval Augmented Generation (RAG) [23] is a framework designed to connect LLMs to external data, thus updating their knowledge base and improving accuracy without costly retraining.",
        "page": 3,
        "question_type": "Điều kiện áp dụng một phương pháp",
        "language": "vi",
        "source_file": "data/01_raw/08_tai-lieu-huong-dan-guides/en/EN_GD_008_Tutorial on Diffusion Models.pdf"
    },
    {
        "id": "GOLD-08-008",
        "doc_id": "EN_GD_009_Tutorial_on_Generative_AI_Models",
        "chunk_id": "EN_GD_009_Tutorial_on_Generative_AI_Models_C000007",
        "question": "What is the interaction procedure between an agent and its environment in a Markov Decision Process (MDP), and how does Reinforcement Learning (RL) differ when parameters are unknown?",
        "answer": "In an MDP, at each time step t, the learner (agent) measures the current state X_t in state space X, chooses an action U_t in action space U according to a policy, and receives an immediate reward R(X_t, U_t), with future rewards discounted by factor gamma in (0, 1). While an MDP assumes transition dynamics and reward parameters are fully known to determine an optimal policy, Reinforcement Learning (RL) operates in environments where the parameters of the underlying MDP are constant but not known to the learner, requiring them to be learned through active experimentation.",
        "evidence": "In an MDP, at each time** $t ,$ **the** learner (also known as the actor or the agent) measures the **state** $X _ { t } \\in \\mathcal { X }$ **. Based on this measurement, the learner chooses an action** $U _ { t } \\in \\mathcal { U } ,$ **, and receives a** reward $R ( X _ { t } , U _ { t } )$ **. Future rewards are discounted by a discount factor** $\\gamma \\in ( 0 , 1 )$ **. The rule by which** the current action $U _ { t }$ is chosen as a function of the current state $X _ { t }$ **is known as a policy. With each policy, one can associate the expected value of the total (discounted) reward over time. The problem is to find the best policy.",
        "page": 2,
        "question_type": "Quy trình thực hiện một công việc",
        "language": "en",
        "source_file": "data/01_raw/08_tai-lieu-huong-dan-guides/en/EN_GD_009_Tutorial on Generative AI Models.pdf"
    },
    {
        "id": "GOLD-08-009",
        "doc_id": "EN_GD_010_Tutorial_on_Graph_Neural_Networks",
        "chunk_id": "EN_GD_010_Tutorial_on_Graph_Neural_Networks_C000015",
        "question": "Trong mô hình Variational Auto-Encoder (VAE), hàm mục tiêu Evidence Lower Bound (ELBO) được định nghĩa và có vai trò như thế nào?",
        "answer": "Trong VAE, Evidence Lower Bound (ELBO) đóng vai trò là hàm mất mát / hàm mục tiêu để tối ưu hóa các tham số phi (bộ mã hóa - encoder) và theta (bộ giải mã - decoder) thông qua các mẫu dữ liệu huấn luyện. ELBO được định nghĩa là kỳ vọng: ELBO(x) = E_{q_phi(z|x)} [ log (p(x,z) / q_phi(z|x)) ]. Về bản chất, ELBO là cận dưới của hàm log hợp lý tiên nghiệm log p(x), giúp tối ưu hóa gián tiếp phân phối dữ liệu phức tạp.",
        "evidence": "The loss function we use here is called the Evidence Lower BOund (ELBO) [24]:\n\nDefinition 1.3. (Evidence Lower Bound) The Evidence Lower Bound is defined as\n\n\\[\n\\mathrm{ELBO} (\\mathbf {x}) \\stackrel {\\mathrm{def}} {=} \\mathbb {E} _ {q _ {\\phi} (\\mathbf {z} | \\mathbf {x})} \\left[ \\log \\frac {p (\\mathbf {x} , \\mathbf {z})}{q _ {\\phi} (\\mathbf {z} | \\mathbf {x})} \\right].\\tag{1.4}\n\\]\n\nYou are certainly puzzled how on the Earth people can come up with this loss function!? Let’s see what ELBO means and how it is derived.\n\nIn a nutshell, ELBO is a lower bound for the prior distribution log $p ( \\mathbf { x } )$ because we can show that",
        "page": 5,
        "question_type": "Giải thích kiến thức chuyên ngành",
        "language": "vi",
        "source_file": "data/01_raw/08_tai-lieu-huong-dan-guides/en/EN_GD_010_Tutorial on Graph Neural Networks.pdf"
    },
    {
        "id": "GOLD-08-010",
        "doc_id": "EN_GD_011_Tutorial_on_Transformer_Models",
        "chunk_id": "EN_GD_011_Tutorial_on_Transformer_Models_C000007",
        "question": "Describe the procedural mechanics of the forward process in Gaussian diffusion models and its behavior as the step count T becomes large.",
        "answer": "In Gaussian diffusion generative models, the forward process transforms an initial data distribution x_0 ~ p* (such as images) into noise by iteratively constructing a sequence of random variables x_1, x_2, ..., x_T through the addition of independent Gaussian noise: x_{t+1} := x_t + eta_t, where eta_t ~ N(0, sigma^2). As the step count T becomes large, the marginal distribution p_T converges close to a pure Gaussian distribution N(0, T*sigma^2), allowing direct approximate sampling from Gaussian noise prior to reverse sampling.",
        "evidence": "For Gaussian diffusion, let $x _ { 0 }$ be a random variable in $\\mathbb { R } ^ { d }$ distributed according to the target distribution $p ^ { * } \\; ( \\mathbf { e . g . }$ , images of dogs). Then construct a sequence of random variables $x _ { 1 } , x _ { 2 } , \\cdots , x _ { T }$ , by successively adding independent Gaussian noise with some small scale σ:\n\n\\[\nx _ {t + 1} := x _ {t} + \\eta_ {t}, \\quad \\eta_ {t} \\sim \\mathcal {N} (0, \\sigma^ {2}).\\tag{1}\n\\]\n\nThis is called the forward process<sup>2</sup>, which transforms the data distribution into a noise distribution.",
        "page": 3,
        "question_type": "Quy trình thực hiện một công việc",
        "language": "en",
        "source_file": "data/01_raw/08_tai-lieu-huong-dan-guides/en/EN_GD_011_Tutorial on Transformer Models.pdf"
    }
]

# Define 20 items for 09_tai-lieu-dai-hoc-quoc-te (10 VI, 10 EN)
gold_09 = [
    # Cornell University (5 items: 2 VI, 3 EN)
    {
        "id": "GOLD-09-001",
        "doc_id": "DOC_CS4700_DT_v9_CPG",
        "chunk_id": "DOC_CS4700_DT_v9_CPG_C000042",
        "question": "How is Information or Entropy mathematically defined and calculated for an arbitrary collection S with positive and negative examples in decision tree learning?",
        "answer": "Information or Entropy measures the 'randomness' or impurity of an arbitrary collection of examples. For a collection S containing p positive examples and n negative examples, training data provides probability estimates p/(p+n) and n/(p+n). Entropy is defined as: I(p/(p+n), n/(p+n)) = - (p/(p+n)) * log2(p/(p+n)) - (n/(p+n)) * log2(n/(p+n)).",
        "evidence": "Information or Entropy measures the “randomness” of an arbitrary collection of examples.\n\nWe don’t have exact probabilities but our training data provides an estimate of the probabilities of positive vs. negative examples given a set of values for the attributes.\n\nFor a collection S, entropy is given as:\n\n\\[\nI (\\frac {p}{p + n}, \\frac {n}{p + n}) = - \\frac {p}{p + n} \\log_ {2} (\\frac {p}{p + n}) - \\frac {n}{p + n} \\log_ {2} (\\frac {n}{p + n})\n\\]\n\nFor a collection S having positive and negative examples\n\np - # positive examples;\n\nn - # negative examples",
        "page": 41,
        "question_type": "Giải thích kiến thức chuyên ngành",
        "language": "en",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/cornell/cs4700/DOC CS4700 DT v9 CPG.pdf"
    },
    {
        "id": "GOLD-09-002",
        "doc_id": "DOC_CS4700_DT_v9_CPG",
        "chunk_id": "DOC_CS4700_DT_v9_CPG_C000030",
        "question": "Trong thuật toán quy nạp cây quyết định từ trên xuống (Top-Down Induction of Decision Tree), các điều kiện nào xác định một nút đã hoàn thành (node 'done') và dừng phân nhánh?",
        "answer": "Trong giải thuật quy nạp cây quyết định từ trên xuống, việc phân nhánh tại một nút được coi là hoàn thành (node 'done') khi thỏa mãn một trong các điều kiện: (1) Nút có nhãn thuần nhất (uniform label, tất cả mẫu cùng thuộc một lớp), (2) Không còn sự không chắc chắn (no further uncertainty), hoặc (3) Không còn thuộc tính/đặc trưng nào để tiếp tục phân chia (no features left).",
        "evidence": "Node “done” when uniform label, “no further Uncertainty,” or no features left",
        "page": 32,
        "question_type": "Quy trình thực hiện một công việc",
        "language": "vi",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/cornell/cs4700/DOC CS4700 DT v9 CPG.pdf"
    },
    {
        "id": "GOLD-09-003",
        "doc_id": "DOC_CS4700_DT_v9_CPG",
        "chunk_id": "DOC_CS4700_DT_v9_CPG_C000033",
        "question": "What principle does Ockham's Razor state for hypothesis selection, and how does it apply as an inductive bias in decision tree induction?",
        "answer": "Ockham's Razor states that, all other things being equal, one should choose the simplest explanation. In decision tree induction, this principle manifests as an inductive bias to find the smallest tree that classifies the training data correctly. However, finding the strictly minimal decision tree is computationally hard (NP-hard).",
        "evidence": "Ockham’s Razor:\n\n– **All other things being equal, choose the simplest explanation Decision Tree Induction:**\n\n– **Find the smallest tree that classifies the training data correctly Problem**\n\n– **Finding the smallest tree is computationally hard** L!",
        "page": 34,
        "question_type": "Điều kiện áp dụng một phương pháp",
        "language": "en",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/cornell/cs4700/DOC CS4700 DT v9 CPG.pdf"
    },
    {
        "id": "GOLD-09-004",
        "doc_id": "EN_UM_COR-CS47_002_CS4700-Games1_v5",
        "chunk_id": "EN_UM_COR-CS47_002_CS4700-Games1_v5_C000004",
        "question": "Trò chơi đối kháng 2 người có tổng bằng không (zero-sum game) khác biệt như thế nào so với bài toán tìm kiếm đơn tác tử (single-agent search problem)?",
        "answer": "Trong trò chơi đối kháng 2 người tổng bằng không với thông tin hoàn hảo: lợi ích của người này là thiệt hại của người kia (utility đối lập, ví dụ điểm +10 của tôi là -10 của đối thủ). Khác với tìm kiếm đơn tác tử (nơi tác tử tự do thực thi chuỗi hành động tới đích), trong trò chơi nhiều tác tử, đối thủ là không thể đoán trước ('unpredictable' opponent), đòi hỏi người chơi phải xây dựng chiến lược (strategy) xác định nước đi đối phó cho mọi phản ứng khả dĩ của đối phương dưới áp lực giới hạn thời gian thực.",
        "evidence": "Zero-sum game of perfect information (fully observable) “my win is your loss” and vice versa; utility of final states opposite for each player. My +10 is your -10.**\n\n**Multi-agent game vs. single-agent search problem**\n\n**\"Unpredictable\" opponent need a strategy: specifies a move for each possible opponent reply. E.g with “huge” lookup table.**",
        "page": 3,
        "question_type": "So sánh các kỹ thuật hoặc cách tiếp cận",
        "language": "vi",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/cornell/cs4700/EN_UM_COR-CS47_002_CS4700-Games1_v5.pdf"
    },
    {
        "id": "GOLD-09-005",
        "doc_id": "EN_UM_COR-CS47_012_CS4700-Search1_v9",
        "chunk_id": "EN_UM_COR-CS47_012_CS4700-Search1_v9_C000013",
        "question": "How is the classic 8-puzzle (sliding tile puzzle) formally formulated as a search problem in terms of states, actions, goal test, and path cost?",
        "answer": "In search problem formulation, the 8-puzzle is defined by: (1) States: configurations/locations of all numbered tiles on the board, (2) Actions: moving the blank square left, right, up, or down, (3) Goal test: reaching the specified goal state where all tiles are in designated order, and (4) Path cost: 1 per move. Finding an optimal solution for the generalized n-puzzle family is NP-hard.",
        "evidence": "states? the boards, i.e., locations of tiles actions? move blank left, right, up, down** <strong><u>goal test?</u></strong> **goal state (given on right; tiles in order)** <strong><u>path cost?</u></strong> **1 per move**\n\n**Note: finding optimal solution of n-puzzle family is NP-hard!",
        "page": 10,
        "question_type": "Hướng dẫn sử dụng phương pháp hoặc công cụ",
        "language": "en",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/cornell/cs4700/EN_UM_COR-CS47_012_CS4700-Search1_v9.pdf"
    },

    # University of Maryland (5 items: 3 VI, 2 EN)
    {
        "id": "GOLD-09-006",
        "doc_id": "EN_UM_UMD-PLAN_008_chap2",
        "chunk_id": "EN_UM_UMD-PLAN_008_chap2_C000011",
        "question": "Trong lý thuyết lập kế hoạch tự động (automated planning), biểu diễn đặc thù miền (domain-specific representation) định nghĩa trạng thái và hành động như thế nào?",
        "answer": "Biểu diễn đặc thù miền (domain-specific representation) được may đo riêng cho một môi trường cụ thể. Trong đó: Trạng thái (State) sử dụng cấu trúc dữ liệu tùy ý (arbitrary data structure); Hành động (Action) bao gồm bộ tứ: head (tên và danh sách tham số), preconditions (các kiểm tra tính toán để dự đoán xem hành động có thể thực thi được hay không), effects (các hiệu ứng thay đổi trạng thái), và cost (chi phí thực hiện).",
        "evidence": "Kinds of Representations\n\n● Domain-specific representation:\n\n▸ tailor-made for a specific environment\n\nState: arbitrary data structure\n\n● Action: (head, preconditions, effects, cost)\n\n▸ head: name and parameter list\n\n• Get actions by instantiating th",
        "page": 7,
        "question_type": "So sánh các kỹ thuật hoặc cách tiếp cận",
        "language": "vi",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/maryland/ai-planning-learning/EN_UM_UMD-PLAN_008_chap2.pdf"
    },
    {
        "id": "GOLD-09-007",
        "doc_id": "EN_UM_UMD-PLAN_009_chap3_sec1_2",
        "chunk_id": "EN_UM_UMD-PLAN_009_chap3_sec1_2_C000005",
        "question": "Outline the procedural steps of deterministic Forward Search in classical state-space planning.",
        "answer": "In classical deterministic state-space planning, Forward-search(Sigma, s0, g) proceeds as follows: (1) Initialize current state S <- s0 and plan pi <- empty sequence <>. (2) While current state s is not equal to goal state g, verify if Applicable(s) is empty; if empty, return failure. (3) Nondeterministically select an applicable action a in Applicable(s). (4) Transition to next state s <- gamma(s, a). (5) Append action a to plan pi (pi <- pi . a) and continue until reaching the goal.",
        "evidence": "3.1. Forward Search\n\nForward-search $( \\Sigma , s _ { 0 } , g )$\n\n\\[\nS \\leftarrow S _ {0}; \\pi \\leftarrow \\langle \\rangle\n\\]\n\n**while** $s \\neq g$ **do**\n\n**if** $A p p l i c a b l e ( s ) = \\emptyset$ **then return** failure nondeterministically cho",
        "page": 4,
        "question_type": "Quy trình thực hiện một công việc",
        "language": "en",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/maryland/ai-planning-learning/EN_UM_UMD-PLAN_009_chap3_sec1_2.pdf"
    },
    {
        "id": "GOLD-09-008",
        "doc_id": "EN_UM_UMD-PLAN_015_chap9",
        "chunk_id": "EN_UM_UMD-PLAN_015_chap9_C000042",
        "question": "Điều kiện bài toán nào đòi hỏi phải áp dụng thuật toán LAO* thay vì thuật toán AO* trong lập kế hoạch cho quá trình quyết định Markov (MDP)?",
        "answer": "Thuật toán AO* chỉ áp dụng được trên các đồ thị AND/OR phi chu trình (acyclic). Khi bài toán lập kế hoạch MDP chứa các chu trình (cyclic MDPs, ví dụ hành động có thể đưa trạng thái quay trở lại trạng thái trước đó do yếu tố ngẫu nhiên), thuật toán LAO* là sự tổng quát hóa cần thiết để xử lý đồ thị có chu trình thông qua việc duy trì tập Fringe(s0, pi) và lặp cập nhật chính sách.",
        "evidence": "LAO\\* (Basic Idea)\n\n● $\\mathrm { L A O ^ { * } }$ : generalization of $\\mathrm { A O ^ { * } }$ for cyclic MDPs",
        "page": 34,
        "question_type": "Điều kiện áp dụng một phương pháp",
        "language": "vi",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/maryland/ai-planning-learning/EN_UM_UMD-PLAN_015_chap9.pdf"
    },
    {
        "id": "GOLD-09-009",
        "doc_id": "EN_UM_UMD-PLAN_015_chap9",
        "chunk_id": "EN_UM_UMD-PLAN_015_chap9_C000052",
        "question": "How does the Upper Confidence Bound (UCB) algorithm normalize rewards and track parameters for each action in the multi-armed bandit problem?",
        "answer": "In multi-armed bandit problems, the UCB algorithm assumes all rewards are between 0 and 1 (normalizing them if they are not). For each possible action a, it tracks: r(a) representing the average reward obtained from action a so far, and n(a) representing the number of times action a has been selected, using these statistics to calculate an upper confidence bound for exploration.",
        "evidence": "UCB (Upper Confidence Bound) Algorithm\n\n● Assume all rewards are between 0 and 1\n\n▸ If they aren’t, normalize them\n\n● For each action $a ,$ let\n\n▸ r(a) = average reward you’ve gotten from a\n\n▸ n(a) = number of times you’ve tried a",
        "page": 42,
        "question_type": "Hướng dẫn sử dụng phương pháp hoặc công cụ",
        "language": "en",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/maryland/ai-planning-learning/EN_UM_UMD-PLAN_015_chap9.pdf"
    },
    {
        "id": "GOLD-09-010",
        "doc_id": "EN_UM_UMD-PLAN_015_chap9",
        "chunk_id": "EN_UM_UMD-PLAN_015_chap9_C000056",
        "question": "Giải thuật UCT (Upper Confidence bounds applied to Trees) hoạt động dựa trên cơ chế nào để mở rộng tìm kiếm trong không gian lập kế hoạch stochastic?",
        "answer": "Thuật toán UCT áp dụng tính toán UCB đệ quy trên bài toán Shortest Stochastic Path (SSP), được điều chỉnh cho mục tiêu cực tiểu hóa chi phí (minimization). Tại mỗi trạng thái s, thuật toán thực hiện Monte Carlo rollout bằng cách chọn hành động a_tilde sử dụng công thức UCB, thực thi a_tilde để nhận trạng thái kế tiếp s', và tiếp tục đệ quy.",
        "evidence": "UCT Algorithm\n\n● Recursive UCB computation on an SSP\n\n▸ Adapted for minimization rather than maximization\n\n● Monte Carlo rollout:\n\n▸ At s, choose action ã using UCB computation",
        "page": 45,
        "question_type": "Giải thích kiến thức chuyên ngành",
        "language": "vi",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/maryland/ai-planning-learning/EN_UM_UMD-PLAN_015_chap9.pdf"
    },

    # MIT (5 items: 2 VI, 3 EN)
    {
        "id": "GOLD-09-011",
        "doc_id": "DOC_ch10_logic2a",
        "chunk_id": "DOC_ch10_logic2a_C000012",
        "question": "Quy trình chuyển đổi một công thức logic mệnh đề sang dạng chuẩn hội (CNF - Conjunctive Normal Form) gồm những bước tuần tự nào?",
        "answer": "Quy trình chuyển đổi công thức logic mệnh đề sang dạng chuẩn hội (CNF) gồm 3 bước chính: (1) Loại bỏ các dấu mũi tên kéo theo (Eliminate arrows): ví dụ (A v B) -> (C -> D) trở thành -(A v B) v (-C v D). (2) Đẩy phép phủ định vào trong (Drive in negations) bằng luật De Morgan: (-A ^ -B) v (-C v D). (3) Phân phối phép tuyển trên phép hội (Distribute) để thu được tích các tuyển: (-A v -C v D) ^ (-B v -C v D).",
        "evidence": "CNF Conversion Example\n\n\\[\n(A \\lor B) \\rightarrow (C \\rightarrow D)\n\\]\n\n1. Eliminate arrows\n\n\\[\n- (A \\lor B) \\lor (\\neg C \\lor D)\n\\]\n\n2. Drive in negations\n\n\\[\n(\\neg A \\land \\neg B) \\lor (\\neg C \\lor D)\n\\]\n\n3. Distribute",
        "page": 4,
        "question_type": "Quy trình thực hiện một công việc",
        "language": "vi",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/mit/ai-lecture-notes/DOC ch10 logic2a.pdf"
    },
    {
        "id": "GOLD-09-012",
        "doc_id": "EN_UM_MIT-AI-LN_003_ch11_logicprog",
        "chunk_id": "EN_UM_MIT-AI-LN_003_ch11_logicprog_C000006",
        "question": "In computational logic and logic programming, what is the formal definition of a Horn clause, and how is it used as a consistency constraint?",
        "answer": "In logic programming and knowledge representation, a clause is formally defined as a Horn clause if it contains at most one positive literal. When written with zero positive literals (e.g., ~P1 v ... v ~Pn), it functions as a Consistency Constraint, expressing that propositions P1 through Pn cannot all be simultaneously true.",
        "evidence": "Slide 11.1.6\n\n• A clause is Horn if it has at most one positive literal\n\n(Consistency Constraint)",
        "page": 2,
        "question_type": "Giải thích kiến thức chuyên ngành",
        "language": "en",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/mit/ai-lecture-notes/EN_UM_MIT-AI-LN_003_ch11_logicprog.pdf"
    },
    {
        "id": "GOLD-09-013",
        "doc_id": "EN_UM_MIT-AI-LN_008_ch2_search2",
        "chunk_id": "EN_UM_MIT-AI-LN_008_ch2_search2_C000019",
        "question": "How does Uniform Cost (UC) search operate regarding path identification, and how can a goal-directed bias be introduced?",
        "answer": "Uniform Cost (UC) search attempts to systematically identify the shortest path to every state in the graph in order of path cost, without having any specific bias toward finding a path to a goal node early in the search. A goal-directed search bias can be introduced by means of a heuristic function h(N), which provides an estimate of the cost from node N to a goal state.",
        "evidence": "Slide 2.5.6\n\nUC is really trying to identify the shortest path to every state in the graph in order. It has no particular bias to finding a path to a goal early in the search.\n\nWe can introduce such a bias by means of heuristic function h(N), which i",
        "page": 11,
        "question_type": "So sánh các kỹ thuật hoặc cách tiếp cận",
        "language": "en",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/mit/ai-lecture-notes/EN_UM_MIT-AI-LN_008_ch2_search2.pdf"
    },
    {
        "id": "GOLD-09-014",
        "doc_id": "EN_UM_MIT-AI-LN_007_ch2_search1",
        "chunk_id": "EN_UM_MIT-AI-LN_007_ch2_search1_C000008",
        "question": "Lớp giải thuật tìm kiếm đơn giản nhất trong không gian trạng thái là gì và bao gồm những thuật toán cụ thể nào?",
        "answer": "Lớp giải thuật tìm kiếm đơn giản nhất là lớp tìm kiếm mù / không có thông tin dẫn đường tìm bất kỳ đường đi nào (uninformed, any-path algorithms). Hai thuật toán tiêu biểu thuộc lớp này là tìm kiếm theo chiều sâu (depth-first search) và tìm kiếm theo chiều rộng (breadth-first search).",
        "evidence": "Slide 2.2.1\n\nSo, let's look at the different classes of search algorithms that we will be exploring. The simplest class is that of the **uninformed, any-path** algorithms. In particular, we will look at **depth-first** and **breadth-first** search.",
        "page": 4,
        "question_type": "Hướng dẫn sử dụng phương pháp hoặc công cụ",
        "language": "vi",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/mit/ai-lecture-notes/EN_UM_MIT-AI-LN_007_ch2_search1.pdf"
    },
    {
        "id": "GOLD-09-015",
        "doc_id": "EN_UM_MIT-AI-EXAM_004_quiz1_review_sol",
        "chunk_id": "EN_UM_MIT-AI-EXAM_004_quiz1_review_sol_C000009",
        "question": "In two-player game search tree evaluation, what information is represented by the node types, arc labels, and bottom layer leaf numbers?",
        "answer": "In two-player game search trees, the alternating layers represent MAX and MIN player decision turns, where the top root node is typically a MAX node. The labels along the tree arcs indicate specific moves or actions available to the current player, and the numbers located in the bottom layer represent the terminal outcome payoffs of the game to the MAX player.",
        "evidence": "6 Game Search (10 points)\n\nConsider the game tree shown below. The top node is a max node. The labels on the arcs are the moves. The numbers in the bottom layer are the values of the different outcomes of the game to the max player.",
        "page": 8,
        "question_type": "Quy trình thực hiện một công việc",
        "language": "en",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/mit/ai-exams/EN_UM_MIT-AI-EXAM_004_quiz1_review_sol.pdf"
    },

    # UC Berkeley (5 items: 3 VI, 2 EN)
    {
        "id": "GOLD-09-016",
        "doc_id": "EN_UM_UCB_000_lec01",
        "chunk_id": "EN_UM_UCB_000_lec01_C000054",
        "question": "Trong khoa học trí tuệ nhân tạo, thuật ngữ 'Quyết định hợp lý' (Rational Decisions) và 'Tính hợp lý' (Rationality) được định nghĩa chính xác theo nghĩa kỹ thuật như thế nào?",
        "answer": "Trong AI, khái niệm hợp lý (rational) được định nghĩa rất cụ thể: Một hành vi hoặc quyết định được coi là hợp lý khi nó tối đa hóa việc đạt được các mục tiêu đã định sẵn. Các mục tiêu này được thể hiện thông qua độ hữu dụng (utility) của các kết quả. Do thế giới thực luôn chứa đựng sự bất định, tính hợp lý đòi hỏi tác tử phải hành động để tối đa hóa kỳ vọng hữu dụng (acting to maximize expected utility).",
        "evidence": "Rational Decisions\n\n▪ We’ll use the term **rational** in a very specific, technical way:\n\n▪ Rational: maximally achieving pre-defined goals\n\n▪ Goals are expressed in terms of the **utility** of outcomes\n\n▪ World is uncertain, so we’ll use **expected** utility\n\n▪ Being rational means acting to **maximize your expected utility**",
        "page": 41,
        "question_type": "Giải thích kiến thức chuyên ngành",
        "language": "vi",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/uc-berkeley/EN_UM_UCB_000_lec01.pdf"
    },
    {
        "id": "GOLD-09-017",
        "doc_id": "DOC_Fall_2013",
        "chunk_id": "DOC_Fall_2013_C000005",
        "question": "Under what condition is the value function V_k(s) guaranteed to be monotonically non-decreasing as the number of iterations k increases in Value Iteration?",
        "answer": "In Markov Decision Processes (MDPs), as the number of iterations k increases in Value Iteration, the value estimate V_k(s) cannot decrease (is monotonically non-decreasing) when all cell-entry rewards are non-negative (e.g. in [0, 1] or zero) and initial values are non-negative.",
        "evidence": "(i) [2 pts] As the number of iterations k of value iteration increases, V<sub>k</sub>(s) cannot decrease when all cell-e",
        "page": 5,
        "question_type": "Điều kiện áp dụng một phương pháp",
        "language": "en",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/uc-berkeley/2013/DOC Fall 2013.pdf"
    },
    {
        "id": "GOLD-09-018",
        "doc_id": "EN_UM_UCB-2019_003_Spring_2019",
        "chunk_id": "EN_UM_UCB-2019_003_Spring_2019_C000009",
        "question": "Quy trình thuật toán Khử biến (Variable Elimination) trong mạng Bayes sinh ra các nhân tố trung gian (factors) như thế nào khi biến B được chọn khử đầu tiên?",
        "answer": "Trong thuật toán Variable Elimination để tính xác suất suy diễn trên mạng Bayes, khi khử một biến B đầu tiên, tất cả các bảng xác suất có điều kiện (CPTs) chứa biến B được nhân lại với nhau và sau đó tính tổng biên gộp trên miền giá trị của B. Kết quả tạo ra một nhân tố mới f chứa tập hợp tất cả các biến liên quan còn lại.",
        "evidence": "Q4. [9 pts] Inexpensive Elimination\n\nIn this problem, we will be using the Bayes Net below. Assume all random variables are binary-valued.\n\n(a) [1 pt] Consider using Variable Elimination to get $P ( C , G | D = d )$\n\nWhat is the factor generated if B",
        "page": 10,
        "question_type": "Quy trình thực hiện một công việc",
        "language": "vi",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/uc-berkeley/2019/EN_UM_UCB-2019_003_Spring_2019.pdf"
    },
    {
        "id": "GOLD-09-019",
        "doc_id": "EN_UM_UCB-2014_002_Fall_2014sol",
        "chunk_id": "EN_UM_UCB-2014_002_Fall_2014sol_C000005",
        "question": "In game tree search over interval outcomes [lower, upper], why is alpha-beta style branch pruning impossible when both MIN and MAX players are optimistic?",
        "answer": "When both MAX and MIN players are optimistic (both seeking to optimize their best possible outcome rather than worst-case outcome), each player evaluates a node by its maximum upper bound. Because an optimistic player considers an unexplored leaf node with unbounded interval [-inf, +inf] to be ideal, no unvisited leaf can be safely pruned, as it might potentially yield that optimal payoff.",
        "evidence": "Suppose that min and max are both optimistic: both try to optimize their best possible outcomes. Is pruning possible in this scenario? If so, write the pruning condition which, if true, would lead to maximal pruning while evaluating a max node. If not, explain why not.\n\nIn this case pruning is not possible. Because the players are optimistic, both will think that a leaf node with interval [−∞, ∞] is ideal, so no leaf can be pruned in case it might be such a node.",
        "page": 4,
        "question_type": "So sánh các kỹ thuật hoặc cách tiếp cận",
        "language": "en",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/uc-berkeley/2014/EN_UM_UCB-2014_002_Fall_2014sol.pdf"
    },
    {
        "id": "GOLD-09-020",
        "doc_id": "EN_UM_UCB-2014_002_Fall_2014sol",
        "chunk_id": "EN_UM_UCB-2014_002_Fall_2014sol_C000004",
        "question": "Tác tử phản xạ dựa trên mô hình (model-based reflex agent) duy trì trạng thái nội bộ nhằm mục đích gì và có ưu thế gì trong môi trường quan sát một phần?",
        "answer": "Tác tử phản xạ dựa trên mô hình duy trì một trạng thái nội bộ (internal state) và liên tục cập nhật trạng thái này khi nhận được thêm thông tin qua các cảm nhận (percepts). Trạng thái nội bộ đại diện cho tri thức của tác tử về hiện trạng thế giới bên ngoài dựa trên toàn bộ lịch sử cảm nhận trước đó, giúp tác tử đưa ra quyết định chính xác trong các môi trường quan sát một phần (partially observable environments) - nơi một cảm nhận tức thời không đủ để phản ánh toàn bộ bối cảnh thế giới.",
        "evidence": "A model-based reflex agent maintains some internal state that it updates as the agent collects more information through percepts.\n\nThe internal state represents in some form what the agent knows about the external state of the world given the percepts to date, which is a good idea for partially observable environments.",
        "page": 2,
        "question_type": "So sánh các kỹ thuật hoặc cách tiếp cận",
        "language": "vi",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/uc-berkeley/2014/EN_UM_UCB-2014_002_Fall_2014sol.pdf"
    }
]

# Validation
print("\n--- VALIDATING GOLD-08 ---")
for item in gold_08:
    cid = item["chunk_id"]
    assert cid in chunks_dict, f"Missing chunk {cid}"
    c = chunks_dict[cid]
    assert c["doc_id"] == item["doc_id"], f"Doc mismatch for {cid}"
    # check evidence exact match
    if item["evidence"] not in c["text"]:
        print(f"FAILED EVIDENCE MATCH for {item['id']} ({cid}):")
        print("Evidence:", repr(item["evidence"][:80]))
        print("Chunk:", repr(c["text"][:80]))
        raise ValueError(f"Evidence not found in {cid}")
    else:
        print(f"PASS: {item['id']} -> chunk verified, len={len(item['evidence'])}")

print("\n--- VALIDATING GOLD-09 ---")
for item in gold_09:
    cid = item["chunk_id"]
    assert cid in chunks_dict, f"Missing chunk {cid}"
    c = chunks_dict[cid]
    assert c["doc_id"] == item["doc_id"], f"Doc mismatch for {cid}"
    # check evidence exact match
    if item["evidence"] not in c["text"]:
        print(f"FAILED EVIDENCE MATCH for {item['id']} ({cid}):")
        print("Evidence:", repr(item["evidence"][:80]))
        print("Chunk:", repr(c["text"][:80]))
        raise ValueError(f"Evidence not found in {cid}")
    else:
        print(f"PASS: {item['id']} -> chunk verified, len={len(item['evidence'])}")

# Check Language balance
all_items = gold_08 + gold_09
vi_count = sum(1 for x in all_items if x["language"] == "vi")
en_count = sum(1 for x in all_items if x["language"] == "en")
print(f"\nTotal items: {len(all_items)}")
print(f"Vietnamese: {vi_count}, English: {en_count}")
assert vi_count == 15, f"Expected 15 VI, got {vi_count}"
assert en_count == 15, f"Expected 15 EN, got {en_count}"

# Write JSONL outputs
out_dir = Path("data/evaluation/gold")
out_dir.mkdir(parents=True, exist_ok=True)

path_08 = out_dir / "08_tai-lieu-huong-dan-guides.jsonl"
with path_08.open("w", encoding="utf-8") as f:
    for item in gold_08:
        f.write(json.dumps(item, ensure_ascii=False) + "\n")
print(f"Wrote {len(gold_08)} items to {path_08}")

path_09 = out_dir / "09_tai-lieu-dai-hoc-quoc-te.jsonl"
with path_09.open("w", encoding="utf-8") as f:
    for item in gold_09:
        f.write(json.dumps(item, ensure_ascii=False) + "\n")
print(f"Wrote {len(gold_09)} items to {path_09}")

print("\nALL 30 QUESTIONS VERIFIED AND SAVED SUCCESSFULLY!")
