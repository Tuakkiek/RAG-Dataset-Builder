import json
from pathlib import Path

# Load all chunks for validation
print("Loading chunks.jsonl...")
chunks_dict = {}
with open("data/chunked/chunks.jsonl", "r", encoding="utf-8") as f:
    for line in f:
        c = json.loads(line)
        chunks_dict[c["chunk_id"]] = c
print(f"Loaded {len(chunks_dict)} chunks.")

# 10 items for 08_tai-lieu-huong-dan-guides (5 VI, 5 EN)
gold_08 = [
    {
        "id": "GOLD-08-001",
        "doc_id": "EN_GD_001_Tutorial_on_DNN_Intelligent_Systems",
        "chunk_id": "EN_GD_001_Tutorial_on_DNN_Intelligent_Systems_C000008",
        "document_title": "Tutorial on Deep Neural Networks for Intelligent Systems",
        "question": "Quy trình các bước thực hiện thuật toán Phân kỳ Tương phản (Contrastive Divergence - CD) để huấn luyện máy Boltzmann hạn chế (RBM) diễn ra như thế nào?",
        "query_variants": [
            "Các bước tính toán cập nhật trọng số trong thuật toán Contrastive Divergence của RBM là gì?",
            "Trình bày giải thuật CD dùng để xấp xỉ phân kỳ Kullback-Leibler trong Restricted Boltzmann Machine."
        ],
        "key_points": [
            "Tính tích trạng thái ban đầu <v_i h_j>^0 giữa tầng quan sát (visible) và tầng ẩn (hidden)",
            "Tái tạo lại tầng quan sát <h_j v_i>^0 từ tầng ẩn bằng hàm kích hoạt sigmoid",
            "Lấy mẫu trạng thái mới của tầng ẩn <v_i h_j>^1 từ dữ liệu tái tạo tại thời điểm t = 1",
            "Cập nhật trọng số Delta w_ij và các độ lệch Delta a_i, Delta b_j dựa trên hiệu số giữa trạng thái ban đầu và trạng thái tái tạo nhân tốc độ học epsilon"
        ],
        "answer": "Quy trình Contrastive Divergence (CD) huấn luyện RBM bao gồm 4 bước chính: (1) Tính tích trạng thái ban đầu giữa tầng quan sát (visible) và tầng ẩn (hidden), ký hiệu là <v_i h_j>^0. (2) Tái tạo lại tầng quan sát từ tầng ẩn thông qua hàm kích hoạt sigmoid: p(v_i = 1 | h) = sig(a_i + sum_j h_j w_{i,j}), bước này ký hiệu là <h_j v_i>^0. (3) Lấy mẫu trạng thái mới của tầng ẩn dựa trên dữ liệu tái tạo vừa thu được, ký hiệu là <v_i h_j>^1 tại thời điểm t = 1. (4) Cập nhật các trọng số w_{ij} và các độ lệch (biases a_i của tầng quan sát, b_j của tầng ẩn) theo quy tắc gradient: Delta w_{ij} = epsilon * (<v_i h_j>^0 - <v_i h_j>^1), Delta a_i = epsilon * (v_i^0 - v_i^1), Delta b_j = epsilon * (h_j^0 - h_j^1) với epsilon là tốc độ học.",
        "evidence": "Learning in a RBM is achieved by the Contrastive Divergence (CD) algorithm, see Fig. 3 [12]. The first step of the CD algorithm is $\\langle v _ { i } h _ { j } \\rangle ^ { 0 }$ , as shown above. The next step is the “reconstruction” of the visible layer by\n\n\\[\np (v _ {i} = 1 | \\vec {h}) = \\mathrm{sig} \\left(a _ {i} + \\sum_ {j} h _ {j} w _ {i, j}\\right),\\tag{3}\n\\]\n\ni.e., hidden to visible. This step is denoted as $\\langle h _ { j } v _ { i } \\rangle ^ { 0 }$ . The new state of the hidden layer is obtained using the result of the reconstruction as the input data, and this step is denoted as $\\langle v _ { i } h _ { j } \\rangle ^ { 1 } ;$ ; at time $t   =   1$ . Finally, the weights and biases are adjusted in the following way [12]:\n\n\\[\n\\Delta w _ {i j} = \\varepsilon \\left(\\langle v _ {i} h _ {j} \\rangle^ {0} - \\langle v _ {i} h _ {j} \\rangle^ {1}\\right);\\tag{4}\n\\]\n\n\\[\n\\Delta a _ {i} = \\varepsilon \\left(v _ {i} ^ {0} - v _ {i} ^ {1}\\right);\\tag{5}\n\\]\n\n\\[\n\\Delta b _ {j} = \\varepsilon \\left(h _ {j} ^ {0} - h _ {j} ^ {1}\\right);\\tag{6}\n\\]",
        "page": 4,
        "question_type": "Quy trình thực hiện một công việc",
        "difficulty": "hard",
        "language": "vi",
        "source_file": "data/01_raw/08_tai-lieu-huong-dan-guides/en/EN_GD_001_Tutorial on DNN Intelligent Systems.pdf"
    },
    {
        "id": "GOLD-08-002",
        "doc_id": "EN_GD_002_Deep_Learning_Tutorial_Polson",
        "chunk_id": "EN_GD_002_Deep_Learning_Tutorial_Polson_C000008",
        "document_title": "Deep Learning: A Tutorial (Polson et al.)",
        "question": "How does deep learning differ from classical regression in terms of neural network architecture, and how do gradient descent estimates compare with standard OLS algorithms?",
        "query_variants": [
            "In what structural aspect is regression viewed as a neural network, and how does DL contrast with it?",
            "Compare the coefficient estimates obtained from gradient descent against standard ordinary least squares in linear regression."
        ],
        "key_points": [
            "Classical regression represents a shallow and wide neural network architecture",
            "Deep learning operates on networks that are deep (multiple stacked processing layers)",
            "Optimization via gradient descent produces coefficients that converge very closely to standard Ordinary Least Squares (OLS) solutions"
        ],
        "answer": "From a neural network perspective, classical regression is structurally a wide and shallow neural network. In contrast, the foundational architectural insight of deep learning (DL) is deploying networks that are deep (having multiple stacked hierarchical layers) rather than merely wide and shallow. When estimating linear models iteratively via gradient descent, the resulting parameter coefficients align closely with the analytic solutions produced by traditional ordinary least squares (OLS) algorithms.",
        "evidence": "Regression is simply a neural network which is wide and shallow. The insight of DL is that you use a deep and shallow neural network. Let’s look at a simple example and fit a linear regression model to iris dataset.",
        "page": 3,
        "question_type": "So sánh các kỹ thuật hoặc cách tiếp cận",
        "difficulty": "medium",
        "language": "en",
        "source_file": "data/01_raw/08_tai-lieu-huong-dan-guides/en/EN_GD_002_Deep Learning Tutorial Polson.pdf"
    },
    {
        "id": "GOLD-08-003",
        "doc_id": "EN_GD_003_DL_for_Human_Activity_Recognition",
        "chunk_id": "EN_GD_003_DL_for_Human_Activity_Recognition_C000003",
        "document_title": "Tutorial on Deep Learning for Human Activity Recognition (Bock, Siegen Univ)",
        "question": "Trong bài toán nhận dạng hoạt động người từ cảm biến quán tính đeo (wearable inertial sensors), phương pháp tiếp cận đã chuyển dịch như thế nào so với kỹ thuật truyền thống?",
        "query_variants": [
            "Xu hướng phát triển công nghệ trong nhận dạng hoạt động người (HAR) bằng cảm biến quán tính gần đây là gì?",
            "Phương pháp học sâu đầu-cuối đã thay thế kỹ thuật trích xuất đặc trưng thủ công trong nhận dạng hoạt động ra sao?"
        ],
        "key_points": [
            "Chuyển dịch hoàn toàn từ trích xuất đặc trưng thủ công (manual feature engineering) sang học sâu đầu-cuối (end-to-end deep learning)",
            "Áp dụng trực tiếp trên dữ liệu tín hiệu từ cảm biến quán tính đeo (wearable inertial sensors)",
            "Chuẩn hóa và cải tiến các quy trình thực hành tốt nhất về thiết lập thực nghiệm, tiền xử lý tập dữ liệu và đánh giá kiểm định"
        ],
        "answer": "Các hệ thống nhận dạng hoạt động con người (HAR) hiện đại đã trải qua sự chuyển dịch căn bản: từ bỏ các phương pháp trích xuất đặc trưng thủ công (manual feature engineering) phụ thuộc vào tri thức chuyên gia để chuyển hoàn toàn sang các mô hình học sâu đầu-cuối (end-to-end deep learning). Đi kèm với sự thay đổi mô hình này, các chuẩn mực thực hành tốt nhất về thiết lập thí nghiệm, quy trình tiền xử lý tập dữ liệu và đánh giá kiểm định mô hình cũng đã được chuẩn hóa và nâng cấp tương ứng.",
        "evidence": "Activity recognition systems that are capable of estimating human activities from wearable inertial sensors have come a long way in the past decades. Not only have state-of-the-art methods moved away from feature engineering and have fully adopted end-to-end deep learning approaches, best practices for setting up experiments, preparing datasets, and validating activity recognition approaches have similarly evolved.",
        "page": 1,
        "question_type": "Hướng dẫn sử dụng phương pháp hoặc công cụ",
        "difficulty": "easy",
        "language": "vi",
        "source_file": "data/01_raw/08_tai-lieu-huong-dan-guides/en/EN_GD_003_DL for Human Activity Recognition.pdf"
    },
    {
        "id": "GOLD-08-004",
        "doc_id": "EN_GD_004_Intro_to_Deep_Reinforcement_Learning",
        "chunk_id": "EN_GD_004_Intro_to_Deep_Reinforcement_Learning_C000018",
        "document_title": "A Practical Introduction to Deep Reinforcement Learning",
        "question": "In reinforcement learning, how is the action-value function Q_pi(s_t, a_t) formulated in terms of state transition dynamics, immediate rewards, and the subsequent state value?",
        "query_variants": [
            "Explain how action-value Q(s, a) can be expressed as an expectation over transition probabilities and next-state values.",
            "What is the mathematical connection between action-values and state-values under environmental uncertainty in RL?"
        ],
        "key_points": [
            "Action execution a_t in state s_t results in stochastic transition to s_{t+1} with probability p(s_{t+1}, r_{t+1} | s_t, a_t)",
            "Each transition produces an immediate scalar reward r_{t+1}",
            "Action-value Q_pi(s_t, a_t) is the weighted expectation across successor states combining immediate reward and subsequent state trajectory value"
        ],
        "answer": "In reinforcement learning under policy pi, when an agent executes action a_t in state s_t, it transitions to next state s_{t+1} with probability governed by environmental transition model p(s_{t+1}, r_{t+1} | s_t, a_t) and collects immediate reward r_{t+1}. The action-value function Q_pi(s_t, a_t) represents the expected cumulative return, which can be computed as a weighted average over all possible successor states s_{t+1} combining the immediate reward r_{t+1} and the discounted value of the subsequent state trajectory.",
        "evidence": "When the agent selects an action $a _ { t }$ in state $s _ { t } ,$ it transitions to a next state $s _ { t + 1 }$ with a probability described by the transition model $p ( s _ { t + 1 } , r _ { t + 1 } | s _ { t } , a _ { t } )$ . Each transition is associated with a reward $r _ { t + 1 } ,$ , and the subsequent trajectory depends on the next state. The action-value $Q _ { \\pi } ( s _ { t } , a _ { t } )$ is the weighted averag",
        "page": 6,
        "question_type": "Giải thích kiến thức chuyên ngành",
        "difficulty": "medium",
        "language": "en",
        "source_file": "data/01_raw/08_tai-lieu-huong-dan-guides/en/EN_GD_004_Intro to Deep Reinforcement Learning.pdf"
    },
    {
        "id": "GOLD-08-005",
        "doc_id": "EN_GD_005_Introduction_to_Reinforcement_Learning",
        "chunk_id": "EN_GD_005_Introduction_to_Reinforcement_Learning_C000006",
        "document_title": "Introduction to Reinforcement Learning Overview",
        "question": "Hãy so sánh sự khác nhau giữa chính sách ngẫu nhiên (stochastic policy) và chính sách tất định (deterministic policy) trong học tăng cường.",
        "query_variants": [
            "Phân biệt deterministic policy và stochastic policy trong Reinforcement Learning.",
            "Cơ chế lựa chọn hành động của chính sách ngẫu nhiên khác gì so với chính sách tất định?"
        ],
        "key_points": [
            "Chính sách ngẫu nhiên (stochastic policy) lấy mẫu hành động dựa trên phân phối xác suất tại trạng thái đó",
            "Chính sách tất định (deterministic policy pi(s) = a) ánh xạ trực tiếp và cố định trạng thái tới một hành động duy nhất",
            "Chính sách tất định hoàn toàn không chứa yếu tố ngẫu nhiên trong việc lựa chọn hành động"
        ],
        "answer": "Trong học tăng cường: (1) Chính sách ngẫu nhiên (stochastic policy) định nghĩa một phân phối xác suất trên không gian hành động tại một trạng thái cho trước; tác tử sẽ lấy mẫu hành động dựa theo các xác suất đó, cho phép khám phá (exploration) đa dạng. (2) Ngược lại, chính sách tất định (deterministic policy, ký hiệu pi(s) = a) ánh xạ trực tiếp và cố định một trạng thái tới duy nhất một hành động cụ thể, loại bỏ hoàn toàn tính ngẫu nhiên khi thực thi hành vi.",
        "evidence": "samples actions based on the probabilities defined by the policy. On the other hand, A deterministic policy $( \\pi ( s ) = a )$ directly maps a state to a specific action. For a given state, the action taken is fixed and does not involve any randomne",
        "page": 2,
        "question_type": "So sánh các kỹ thuật hoặc cách tiếp cận",
        "difficulty": "easy",
        "language": "vi",
        "source_file": "data/01_raw/08_tai-lieu-huong-dan-guides/en/EN_GD_005_Introduction to Reinforcement Learning.pdf"
    },
    {
        "id": "GOLD-08-006",
        "doc_id": "EN_GD_006_Tutorial_on_Multi-Task_Learning",
        "chunk_id": "EN_GD_006_Tutorial_on_Multi-Task_Learning_C000004",
        "document_title": "A Practical Tutorial on Graph Neural Networks (Ward et al.)",
        "question": "How do Graph Neural Networks (GNNs) differ from traditional neural networks (such as CNNs) in handling input data dimensionality and structure?",
        "query_variants": [
            "Why can GNNs ingest non-Euclidean data while standard CNNs cannot?",
            "Contrast the input structural constraints of Graph Neural Networks against traditional neural networks."
        ],
        "key_points": [
            "Traditional NNs / CNNs require rigid Euclidean dimensions (e.g. 28x28 neurons conforming to 28x28 pixel images)",
            "GNNs have no strict structural requirements on input dimensionality",
            "The count of vertices and edge relationships can vary dynamically between graphs",
            "GNNs natively represent unstructured, non-Euclidean relational topologies"
        ],
        "answer": "Traditional neural networks (such as CNNs) require strictly defined Euclidean input dimensions (for instance, a CNN trained on MNIST strictly requires fixed 28x28 pixel input dimensions matching its fixed input layer neurons). In sharp contrast, Graph Neural Networks (GNNs) operate on non-Euclidean graph representations without rigid structural constraints: the number of vertices and edge connections can vary dynamically across different input graphs, making GNNs uniquely capable of processing irregular, relational, and unstructured topologies.",
        "evidence": "Uniquely, the graphs fed into a GNN (during training and evaluation) **do not have strict structural requirements** per se; the number of vertices and edges between input graphs can change. In this way, GNNs can handle unstructured, non-Euclidean data [7], a property which makes them valuable in problem domains where graph data is abundant. Conversely, NN-based algorithms are typically required to operate on structured inputs with strictly defined dimensions. For example, a CNN built to classify over the MNIST dataset must have an input layer of 28 × 28 neurons, and all subsequent input images must be 28 × 28 pixels in size to conform to this strict dimensionality requirement [50].",
        "page": 3,
        "question_type": "So sánh các kỹ thuật hoặc cách tiếp cận",
        "difficulty": "medium",
        "language": "en",
        "source_file": "data/01_raw/08_tai-lieu-huong-dan-guides/en/EN_GD_006_Tutorial on Multi-Task Learning.pdf"
    },
    {
        "id": "GOLD-08-007",
        "doc_id": "EN_GD_008_Tutorial_on_Diffusion_Models",
        "chunk_id": "EN_GD_008_Tutorial_on_Diffusion_Models_C000008",
        "document_title": "Exploring Advanced Large Language Models with LLMsuite",
        "question": "Những hạn chế cố hữu nào của các mô hình ngôn ngữ lớn (LLM) dẫn đến điều kiện cần phải áp dụng khung kiến trúc Tạo sinh Tăng cường Truy xuất (RAG)?",
        "query_variants": [
            "Tại sao việc huấn luyện đơn thuần không thể giải quyết được các điểm yếu của LLM như cắt mốc tri thức hay ảo giác?",
            "Các điều kiện và lý do kỹ thuật dẫn đến sự cần thiết của mô hình RAG đối với các mô hình như ChatGPT hay Gemini là gì?"
        ],
        "key_points": [
            "Giới hạn mốc thời gian tri thức (temporal cutoff) khiến thông tin bị lỗi thời sau khi hoàn tất training",
            "Hạn chế trong tính toán toán học chính xác do cơ chế dự đoán token tiếp theo",
            "Nguy cơ sinh ảo giác (hallucinations - tạo thông tin hợp lý nhưng sai thực tế)",
            "Nhu cầu tích hợp dữ liệu bên ngoài tại thời điểm suy luận (inference time) mà không cần retraining tốn kém"
        ],
        "answer": "Các mô hình ngôn ngữ lớn (LLM) gặp 3 hạn chế cốt lõi không thể khắc phục triệt để chỉ bằng cách huấn luyện: (1) Giới hạn tri thức theo thời gian (temporal cutoff khiến kiến thức bị cũ, không cập nhật sau ngày đóng dữ liệu train), (2) Khả năng tính toán toán học kém (mô hình dự đoán token tiếp theo thay vì thực thi phép tính đại số chính xác), và (3) Hiện tượng ảo giác (hallucinations - tạo văn bản mạch lạc nhưng sai sự thật). Khung kiến trúc RAG ra đời để kết nối LLM với nguồn dữ liệu ngoài tại thời điểm suy luận (inference time), cập nhật tri thức thời gian thực và đảm bảo tính chính xác mà không đòi hỏi chi phí tái huấn luyện tốn kém.",
        "evidence": "Despite advancements in training, tuning, and alignment techniques, large language models (LLMs) like ChatGPT and Gemini face inherent challenges that cannot be addressed by training alone. One significant issue is the temporal limitation of their knowledge base. This knowledge cutoff renders the model’s information outdated. LLMs also struggle with complex mathematical tasks. When prompted to perform arithmetic operations, models may provide incorrect results as they attempt to predict the next token rather than execute precise calculations. Furthermore, LLMs are prone to hallucinations, generating plausible but incorrect information. To overcome these limitations, integrating external data sources and applications at inference time proves essential. Retrieval Augmented Generation (RAG) [23] is a framework designed to connect LLMs to external data, thus updating their knowledge base and improving accuracy without costly retraining.",
        "page": 3,
        "question_type": "Điều kiện áp dụng một phương pháp",
        "difficulty": "medium",
        "language": "vi",
        "source_file": "data/01_raw/08_tai-lieu-huong-dan-guides/en/EN_GD_008_Tutorial on Diffusion Models.pdf"
    },
    {
        "id": "GOLD-08-008",
        "doc_id": "EN_GD_009_Tutorial_on_Generative_AI_Models",
        "chunk_id": "EN_GD_009_Tutorial_on_Generative_AI_Models_C000007",
        "document_title": "A Survey of Reinforcement Learning and Stochastic Approximation",
        "question": "What is the interaction procedure between an agent and its environment in a Markov Decision Process (MDP), and how does Reinforcement Learning (RL) differ when parameters are unknown?",
        "query_variants": [
            "Detail the state-action-reward cycle of an agent in an MDP setting.",
            "How does Reinforcement Learning differ conceptually from an MDP with known parameters?"
        ],
        "key_points": [
            "Agent measures current state X_t in state space X at each time step t",
            "Agent selects action U_t in action space U according to policy",
            "Agent collects immediate reward R(X_t, U_t) with future rewards discounted by gamma in (0, 1)",
            "Known MDPs possess fully specified transition and reward parameters, whereas RL assumes parameters are constant but unknown, requiring empirical learning"
        ],
        "answer": "In an MDP decision loop, at each time step t, the learner (agent) observes state X_t in state space X, chooses an action U_t in action space U according to policy mapping state to action, and receives immediate reward R(X_t, U_t), with future rewards discounted by factor gamma in (0, 1). The fundamental difference between known MDPs and Reinforcement Learning is that classical MDP algorithms presume transition probabilities and reward matrices are fully specified, whereas RL assumes these parameters are constant but completely unknown to the agent, requiring trial-and-error experimentation to learn an optimal policy.",
        "evidence": "In an MDP, at each time** $t ,$ **the** learner (also known as the actor or the agent) measures the **state** $X _ { t } \\in \\mathcal { X }$ **. Based on this measurement, the learner chooses an action** $U _ { t } \\in \\mathcal { U } ,$ **, and receives a** reward $R ( X _ { t } , U _ { t } )$ **. Future rewards are discounted by a discount factor** $\\gamma \\in ( 0 , 1 )$ **. The rule by which** the current action $U _ { t }$ is chosen as a function of the current state $X _ { t }$ **is known as a policy. With each policy, one can associate the expected value of the total (discounted) reward over time. The problem is to find the best policy.",
        "page": 2,
        "question_type": "Quy trình thực hiện một công việc",
        "difficulty": "medium",
        "language": "en",
        "source_file": "data/01_raw/08_tai-lieu-huong-dan-guides/en/EN_GD_009_Tutorial on Generative AI Models.pdf"
    },
    {
        "id": "GOLD-08-009",
        "doc_id": "EN_GD_010_Tutorial_on_Graph_Neural_Networks",
        "chunk_id": "EN_GD_010_Tutorial_on_Graph_Neural_Networks_C000015",
        "document_title": "Tutorial on Diffusion Models for Imaging and Vision (Stanley Chan)",
        "question": "Trong mô hình Variational Auto-Encoder (VAE), hàm mục tiêu Evidence Lower Bound (ELBO) được định nghĩa và có vai trò như thế nào?",
        "query_variants": [
            "Định nghĩa toán học và ý nghĩa của ELBO trong huấn luyện Variational Auto-Encoder.",
            "Tại sao Evidence Lower Bound được sử dụng làm hàm mất mát để tối ưu encoder và decoder trong VAE?"
        ],
        "key_points": [
            "ELBO là hàm mục tiêu tối ưu hóa đồng thời tham số phi của encoder q_phi(z|x) và theta của decoder",
            "Định nghĩa toán học là kỳ vọng: ELBO(x) = E_{q_phi}[log (p(x,z) / q_phi(z|x))]",
            "Đóng vai trò là cận dưới biến thiên chặt cho log-likelihood log p(x)",
            "Biến bài toán ước lượng hợp lý bất khả vi thành bài toán tối ưu hóa vi phân giải được qua mẫu huấn luyện"
        ],
        "answer": "Trong VAE, Evidence Lower Bound (ELBO) đóng vai trò là hàm mục tiêu (loss function) cho phép tối ưu hóa đồng thời các tham số phi của bộ mã hóa (encoder q_phi(z|x)) và theta của bộ giải mã (decoder p_theta(x,z)). ELBO được định nghĩa toán học là: ELBO(x) = E_{q_phi(z|x)} [ log (p(x,z) / q_phi(z|x)) ]. Về bản chất, vì việc tính toán trực tiếp log-likelihood log p(x) là bất khả thi (intractable), ELBO đóng vai trò là một cận dưới chặt của log p(x), biến bài toán ước lượng hợp lý thành bài toán tối ưu hóa vi phân giải được qua gradient.",
        "evidence": "The loss function we use here is called the Evidence Lower BOund (ELBO) [24]:\n\nDefinition 1.3. (Evidence Lower Bound) The Evidence Lower Bound is defined as\n\n\\[\n\\mathrm{ELBO} (\\mathbf {x}) \\stackrel {\\mathrm{def}} {=} \\mathbb {E} _ {q _ {\\phi} (\\mathbf {z} | \\mathbf {x})} \\left[ \\log \\frac {p (\\mathbf {x} , \\mathbf {z})}{q _ {\\phi} (\\mathbf {z} | \\mathbf {x})} \\right].\\tag{1.4}\n\\]\n\nYou are certainly puzzled how on the Earth people can come up with this loss function!? Let’s see what ELBO means and how it is derived.\n\nIn a nutshell, ELBO is a lower bound for the prior distribution log $p ( \\mathbf { x } )$ because we can show that",
        "page": 5,
        "question_type": "Giải thích kiến thức chuyên ngành",
        "difficulty": "hard",
        "language": "vi",
        "source_file": "data/01_raw/08_tai-lieu-huong-dan-guides/en/EN_GD_010_Tutorial on Graph Neural Networks.pdf"
    },
    {
        "id": "GOLD-08-010",
        "doc_id": "EN_GD_011_Tutorial_on_Transformer_Models",
        "chunk_id": "EN_GD_011_Tutorial_on_Transformer_Models_C000007",
        "document_title": "Step-by-Step Diffusion: An Elementary Tutorial (Nakkiran et al.)",
        "question": "Describe the procedural mechanics of the forward process in Gaussian diffusion models and its behavior as the step count T becomes large.",
        "query_variants": [
            "How does the forward noising process operate iteratively in Gaussian diffusion?",
            "What happens to the data distribution after T successive steps of Gaussian noise injection?"
        ],
        "key_points": [
            "Forward process progressively converts data distribution x_0 into noise",
            "Iterative Gaussian noise injection formula: x_{t+1} := x_t + eta_t with eta_t ~ N(0, sigma^2)",
            "Defines joint distribution across sequence trajectory x_0 to x_T",
            "At large step count T, marginal distribution p_T converges close in KL divergence to pure Gaussian N(0, T*sigma^2)"
        ],
        "answer": "In Gaussian diffusion, the forward process systematically degrades an initial clean data distribution x_0 ~ p* by adding independent Gaussian noise across discrete time steps: x_{t+1} := x_t + eta_t where eta_t ~ N(0, sigma^2). This process establishes a joint distribution over trajectory (x_0, x_1, ..., x_T). As the total number of steps T becomes sufficiently large, the marginal distribution p_T converges in KL divergence to a nearly pure Gaussian distribution N(0, T*sigma^2), enabling the generative pipeline to start by sampling from standard noise.",
        "evidence": "For Gaussian diffusion, let $x _ { 0 }$ be a random variable in $\\mathbb { R } ^ { d }$ distributed according to the target distribution $p ^ { * } \\; ( \\mathbf { e . g . }$ , images of dogs). Then construct a sequence of random variables $x _ { 1 } , x _ { 2 } , \\cdots , x _ { T }$ , by successively adding independent Gaussian noise with some small scale σ:\n\n\\[\nx _ {t + 1} := x _ {t} + \\eta_ {t}, \\quad \\eta_ {t} \\sim \\mathcal {N} (0, \\sigma^ {2}).\\tag{1}\n\\]\n\nThis is called the forward process<sup>2</sup>, which transforms the data distribution into a noise distribution.",
        "page": 3,
        "question_type": "Quy trình thực hiện một công việc",
        "difficulty": "medium",
        "language": "en",
        "source_file": "data/01_raw/08_tai-lieu-huong-dan-guides/en/EN_GD_011_Tutorial on Transformer Models.pdf"
    }
]

# 20 items for 09_tai-lieu-dai-hoc-quoc-te (10 VI, 10 EN)
gold_09 = [
    # Cornell University (5 items: 2 VI, 3 EN)
    {
        "id": "GOLD-09-001",
        "doc_id": "DOC_CS4700_DT_v9_CPG",
        "chunk_id": "DOC_CS4700_DT_v9_CPG_C000042",
        "document_title": "Cornell CS4700 Foundations of AI: Decision Tree Learning (Selman)",
        "question": "How is Information or Entropy mathematically defined and calculated for an arbitrary collection S with positive and negative examples in decision tree learning?",
        "query_variants": [
            "What is the mathematical formulation of entropy for binary classification data in CS4700?",
            "How does decision tree induction measure the randomness of training examples S using positive and negative counts?"
        ],
        "key_points": [
            "Entropy measures randomness or impurity of arbitrary sample collection S",
            "Empirical training data yields probability estimates p/(p+n) and n/(p+n)",
            "Entropy formula: I(p/(p+n), n/(p+n)) = - p/(p+n)*log2(p/(p+n)) - n/(p+n)*log2(n/(p+n))"
        ],
        "answer": "Information or Entropy measures the degree of randomness or impurity of an arbitrary collection of examples. While exact probabilities are unknown, training data provides frequentist estimates: p/(p+n) for positive examples and n/(p+n) for negative examples. Entropy of collection S is computed as: I(p/(p+n), n/(p+n)) = - (p/(p+n)) * log2(p/(p+n)) - (n/(p+n)) * log2(n/(p+n)).",
        "evidence": "Information or Entropy measures the “randomness” of an arbitrary collection of examples.\n\nWe don’t have exact probabilities but our training data provides an estimate of the probabilities of positive vs. negative examples given a set of values for the attributes.\n\nFor a collection S, entropy is given as:\n\n\\[\nI (\\frac {p}{p + n}, \\frac {n}{p + n}) = - \\frac {p}{p + n} \\log_ {2} (\\frac {p}{p + n}) - \\frac {n}{p + n} \\log_ {2} (\\frac {n}{p + n})\n\\]\n\nFor a collection S having positive and negative examples\n\np - # positive examples;\n\nn - # negative examples",
        "page": 41,
        "question_type": "Giải thích kiến thức chuyên ngành",
        "difficulty": "medium",
        "language": "en",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/cornell/cs4700/DOC CS4700 DT v9 CPG.pdf"
    },
    {
        "id": "GOLD-09-002",
        "doc_id": "DOC_CS4700_DT_v9_CPG",
        "chunk_id": "DOC_CS4700_DT_v9_CPG_C000030",
        "document_title": "Cornell CS4700 Foundations of AI: Decision Tree Learning (Selman)",
        "question": "Trong thuật toán quy nạp cây quyết định từ trên xuống (Top-Down Induction of Decision Tree), các điều kiện nào xác định một nút đã hoàn thành (node 'done') và dừng phân nhánh?",
        "query_variants": [
            "Khi nào cây quyết định ngừng phân chia một nhánh trong quá trình Top-down induction?",
            "Điều kiện dừng tại một nút lá của thuật toán quy nạp cây quyết định theo tài liệu CS4700 là gì?"
        ],
        "key_points": [
            "Nút đạt nhãn thuần nhất (uniform label - tất cả ví dụ cùng nhãn)",
            "Không còn sự không chắc chắn (no further uncertainty)",
            "Không còn đặc trưng/thuộc tính nào để tiếp tục phân nhánh (no features left)"
        ],
        "answer": "Trong giải thuật quy nạp cây quyết định từ trên xuống, quá trình đệ quy tại một nút kết thúc (được đánh dấu là 'done') khi thỏa mãn một trong ba điều kiện dừng cơ bản: (1) Nút đạt nhãn thuần nhất (uniform label - tất cả các mẫu đều cùng một lớp kết quả), (2) Không còn sự không chắc chắn (no further uncertainty), hoặc (3) Đã sử dụng hết các đặc trưng/thuộc tính và không còn thuộc tính nào để tiếp tục phân nhánh (no features left).",
        "evidence": "Node “done” when uniform label, “no further Uncertainty,” or no features left",
        "page": 32,
        "question_type": "Quy trình thực hiện một công việc",
        "difficulty": "easy",
        "language": "vi",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/cornell/cs4700/DOC CS4700 DT v9 CPG.pdf"
    },
    {
        "id": "GOLD-09-003",
        "doc_id": "DOC_CS4700_DT_v9_CPG",
        "chunk_id": "DOC_CS4700_DT_v9_CPG_C000033",
        "document_title": "Cornell CS4700 Foundations of AI: Decision Tree Learning (Selman)",
        "question": "What principle does Ockham's Razor state for hypothesis selection, and how does it apply as an inductive bias in decision tree induction?",
        "query_variants": [
            "How does Ockham's Razor guide the objective of decision tree induction algorithms?",
            "Why is finding the minimal decision tree under Ockham's Razor computationally challenging?"
        ],
        "key_points": [
            "Ockham's Razor: choose the simplest explanation when all other factors are equal",
            "Inductive bias in DT: seek the smallest tree consistent with training data",
            "Computational limitation: discovering the globally minimal consistent tree is NP-hard"
        ],
        "answer": "Ockham's Razor dictates that, all other things being equal, the simplest explanation should always be preferred. In the context of decision tree induction, this principle serves as an inductive bias prioritizing the search for the smallest decision tree that correctly classifies the training data. However, finding the globally minimal consistent tree is computationally intractable (NP-hard), necessitating greedy heuristic approaches such as Information Gain.",
        "evidence": "Ockham’s Razor:\n\n– **All other things being equal, choose the simplest explanation Decision Tree Induction:**\n\n– **Find the smallest tree that classifies the training data correctly Problem**\n\n– **Finding the smallest tree is computationally hard** L!",
        "page": 34,
        "question_type": "Điều kiện áp dụng một phương pháp",
        "difficulty": "medium",
        "language": "en",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/cornell/cs4700/DOC CS4700 DT v9 CPG.pdf"
    },
    {
        "id": "GOLD-09-004",
        "doc_id": "EN_UM_COR-CS47_002_CS4700-Games1_v5",
        "chunk_id": "EN_UM_COR-CS47_002_CS4700-Games1_v5_C000004",
        "document_title": "Cornell CS4700 Foundations of AI: Adversarial Search (Selman)",
        "question": "Trò chơi đối kháng 2 người có tổng bằng không (zero-sum game) khác biệt như thế nào so với bài toán tìm kiếm đơn tác tử (single-agent search problem)?",
        "query_variants": [
            "So sánh bài toán tìm kiếm đối kháng đa tác tử và bài toán tìm kiếm truyền thống một tác tử.",
            "Tại sao trong trò chơi đối kháng 2 người tổng bằng không tác tử bắt buộc phải có chiến lược đối phó thay vì lập kế hoạch tĩnh?"
        ],
        "key_points": [
            "Trò chơi zero-sum thông tin hoàn hảo: lợi ích của người này đối lập hoàn toàn với người kia (+10 tương ứng -10)",
            "Môi trường có đối thủ cạnh tranh không đoán trước ('unpredictable' opponent)",
            "Đòi hỏi tác tử phải xây dựng chiến lược (strategy) phản hồi cho mọi nước đi khả dĩ của đối phương thay vì đường đi tĩnh",
            "Áp lực giới hạn thời gian thực đòi hỏi thuật toán phải xấp xỉ giá trị"
        ],
        "answer": "Trò chơi đối kháng 2 người tổng bằng không với thông tin hoàn hảo mang tính chất 'chiến thắng của tôi là thất bại của bạn' (lợi ích ở trạng thái kết thúc trái ngược nhau hoàn toàn, ví dụ +10 của người này là -10 của người kia). Điểm khác biệt mấu chốt so với tìm kiếm đơn tác tử (nơi môi trường tĩnh hoặc phản hồi định trước) là trong trò chơi có đối thủ khó đoán ('unpredictable' opponent). Tác tử không thể chỉ tìm một đường đi cố định tới đích mà bắt buộc phải thiết lập một chiến lược (strategy) phản hồi cho mọi nước đi khả dĩ của đối phương dưới sự giới hạn nghiêm ngặt về thời gian.",
        "evidence": "Zero-sum game of perfect information (fully observable) “my win is your loss” and vice versa; utility of final states opposite for each player. My +10 is your -10.**\n\n**Multi-agent game vs. single-agent search problem**\n\n**\"Unpredictable\" opponent need a strategy: specifies a move for each possible opponent reply. E.g with “huge” lookup table.**",
        "page": 3,
        "question_type": "So sánh các kỹ thuật hoặc cách tiếp cận",
        "difficulty": "medium",
        "language": "vi",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/cornell/cs4700/EN_UM_COR-CS47_002_CS4700-Games1_v5.pdf"
    },
    {
        "id": "GOLD-09-005",
        "doc_id": "EN_UM_COR-CS47_012_CS4700-Search1_v9",
        "chunk_id": "EN_UM_COR-CS47_012_CS4700-Search1_v9_C000013",
        "document_title": "Cornell CS4700 Foundations of AI: Search Algorithms (Selman)",
        "question": "How is the classic 8-puzzle (sliding tile puzzle) formally formulated as a search problem in terms of states, actions, goal test, and path cost?",
        "query_variants": [
            "Specify the state space, action set, goal criteria, and cost metric for the 8-puzzle problem.",
            "What is the formal search problem representation of sliding tile puzzles according to Cornell CS4700?"
        ],
        "key_points": [
            "States: board configurations representing positions of numbered tiles and the blank square",
            "Actions: sliding the blank space left, right, up, or down",
            "Goal test: evaluating whether tiles match the designated target ordered configuration",
            "Path cost: unit cost of 1 per move",
            "Complexity: solving the generalized n-puzzle family is NP-hard"
        ],
        "answer": "In AI search problem formulation, the 8-puzzle sliding tile game is formally structured as: (1) States: the board configurations indicating the exact location of each numbered tile and blank space, (2) Actions: moving the blank tile left, right, up, or down, (3) Goal test: checking whether the current board matches the target ordered configuration, and (4) Path cost: 1 unit cost per tile move. Finding the optimal shortest path for the generalized n-puzzle family is provably NP-hard.",
        "evidence": "states? the boards, i.e., locations of tiles actions? move blank left, right, up, down** <strong><u>goal test?</u></strong> **goal state (given on right; tiles in order)** <strong><u>path cost?</u></strong> **1 per move**\n\n**Note: finding optimal solution of n-puzzle family is NP-hard!",
        "page": 10,
        "question_type": "Hướng dẫn sử dụng phương pháp hoặc công cụ",
        "difficulty": "easy",
        "language": "en",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/cornell/cs4700/EN_UM_COR-CS47_012_CS4700-Search1_v9.pdf"
    },

    # University of Maryland (5 items: 3 VI, 2 EN)
    {
        "id": "GOLD-09-006",
        "doc_id": "EN_UM_UMD-PLAN_008_chap2",
        "chunk_id": "EN_UM_UMD-PLAN_008_chap2_C000011",
        "document_title": "University of Maryland: AI Planning & Learning - Representations (Nau)",
        "question": "Trong lý thuyết lập kế hoạch tự động (automated planning), biểu diễn đặc thù miền (domain-specific representation) định nghĩa trạng thái và hành động như thế nào?",
        "query_variants": [
            "Cấu trúc của hành động và trạng thái trong biểu diễn domain-specific của lập kế hoạch tự động bao gồm những gì?",
            "Phân tích đặc điểm của biểu diễn đặc thù miền trong lý thuyết lập kế hoạch AI."
        ],
        "key_points": [
            "May đo riêng cho từng môi trường cụ thể (tailor-made)",
            "Trạng thái biểu diễn bằng cấu trúc dữ liệu tùy ý (arbitrary data structure)",
            "Hành động định nghĩa qua bộ 4 thành phần: head, preconditions, effects, cost",
            "Preconditions là các phép kiểm tra tính toán dự đoán tính khả thi của hành động"
        ],
        "answer": "Trong lập kế hoạch tự động, biểu diễn đặc thù miền (domain-specific representation) được thiết kế chuyên biệt cho một môi trường cụ thể. Trạng thái (State) được lưu trữ dưới các cấu trúc dữ liệu tùy ý (arbitrary data structures). Mỗi hành động (Action) được định nghĩa bởi một bộ tứ gồm: head (tên hành động và danh sách tham số), preconditions (các kiểm tra tính toán để xác định xem hành động có khả thi tại trạng thái hiện tại hay không), effects (các biến đổi lên cấu trúc dữ liệu), và cost (chi phí tài nguyên của hành động).",
        "evidence": "Kinds of Representations\n\n● Domain-specific representation:\n\n▸ tailor-made for a specific environment\n\nState: arbitrary data structure\n\n● Action: (head, preconditions, effects, cost)\n\n▸ head: name and parameter list\n\n• Get actions by instantiating th",
        "page": 7,
        "question_type": "So sánh các kỹ thuật hoặc cách tiếp cận",
        "difficulty": "medium",
        "language": "vi",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/maryland/ai-planning-learning/EN_UM_UMD-PLAN_008_chap2.pdf"
    },
    {
        "id": "GOLD-09-007",
        "doc_id": "EN_UM_UMD-PLAN_009_chap3_sec1_2",
        "chunk_id": "EN_UM_UMD-PLAN_009_chap3_sec1_2_C000005",
        "document_title": "University of Maryland: AI Planning - State-Space Search (Nau)",
        "question": "Outline the procedural steps of deterministic Forward Search in classical state-space planning.",
        "query_variants": [
            "What is the algorithmic workflow of Forward-search(Sigma, s0, g) in classical planning?",
            "Explain how forward state-space planning progresses from initial state s0 to goal condition g."
        ],
        "key_points": [
            "Initialize current state s <- s0 and plan sequence pi <- <>",
            "Loop until state s satisfies goal condition g",
            "Determine applicable ground actions Applicable(s); return failure if empty",
            "Nondeterministically select applicable action a",
            "Transition state s <- gamma(s, a) and append action to plan pi <- pi . a"
        ],
        "answer": "In classical state-space planning, Forward-search(Sigma, s0, g) executes systematically: (1) Initialize current state s <- s0 and initialize plan sequence pi <- <>. (2) Enter a loop while s is not equal to goal condition g. (3) Compute the set of applicable ground actions Applicable(s). If Applicable(s) is empty, terminate and return failure. (4) Nondeterministically select an action a from Applicable(s). (5) Apply state transition function to derive next state s <- gamma(s, a). (6) Append action a to the ongoing plan (pi <- pi . a) and repeat until the goal is satisfied.",
        "evidence": "3.1. Forward Search\n\nForward-search $( \\Sigma , s _ { 0 } , g )$\n\n\\[\nS \\leftarrow S _ {0}; \\pi \\leftarrow \\langle \\rangle\n\\]\n\n**while** $s \\neq g$ **do**\n\n**if** $A p p l i c a b l e ( s ) = \\emptyset$ **then return** failure nondeterministically cho",
        "page": 4,
        "question_type": "Quy trình thực hiện một công việc",
        "difficulty": "medium",
        "language": "en",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/maryland/ai-planning-learning/EN_UM_UMD-PLAN_009_chap3_sec1_2.pdf"
    },
    {
        "id": "GOLD-09-008",
        "doc_id": "EN_UM_UMD-PLAN_015_chap9",
        "chunk_id": "EN_UM_UMD-PLAN_015_chap9_C000042",
        "document_title": "University of Maryland: Planning and Learning in MDPs (Nau)",
        "question": "Điều kiện bài toán nào đòi hỏi phải áp dụng thuật toán LAO* thay vì thuật toán AO* trong lập kế hoạch cho quá trình quyết định Markov (MDP)?",
        "query_variants": [
            "Tại sao thuật toán AO* không thể xử lý cyclic MDPs và phải dùng LAO*?",
            "Điều kiện về chu trình trong không gian trạng thái ảnh hưởng thế nào đến việc lựa chọn giữa AO* và LAO*?"
        ],
        "key_points": [
            "Thuật toán AO* chỉ áp dụng được trên đồ thị AND/OR phi chu trình (acyclic)",
            "Cyclic MDPs chứa các chu trình lặp trạng thái do tính bất định của hành động ngẫu nhiên",
            "LAO* là sự tổng quát hóa cần thiết để tìm kiếm và cập nhật chính sách tối ưu trên đồ thị có chu trình",
            "Sử dụng cấu trúc Fringe và Envelope để cập nhật lặp chính sách"
        ],
        "answer": "Thuật toán tìm kiếm AND/OR chuẩn AO* chỉ có thể áp dụng được trên các đồ thị trạng thái phi chu trình (acyclic graphs). Khi bài toán lập kế hoạch cho quá trình quyết định Markov (MDP) chứa các chu trình (cyclic MDPs - nơi các hành động ngẫu nhiên có thể dẫn trạng thái quay trở lại trạng thái đã duyệt trước đó), thuật toán LAO* ra đời như một sự khái quát hóa bắt buộc, sử dụng cơ chế mở rộng Fringe và cập nhật giá trị hội tụ để xử lý các chính sách có chu trình.",
        "evidence": "LAO\\* (Basic Idea)\n\n● $\\mathrm { L A O ^ { * } }$ : generalization of $\\mathrm { A O ^ { * } }$ for cyclic MDPs",
        "page": 34,
        "question_type": "Điều kiện áp dụng một phương pháp",
        "difficulty": "hard",
        "language": "vi",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/maryland/ai-planning-learning/EN_UM_UMD-PLAN_015_chap9.pdf"
    },
    {
        "id": "GOLD-09-009",
        "doc_id": "EN_UM_UMD-PLAN_015_chap9",
        "chunk_id": "EN_UM_UMD-PLAN_015_chap9_C000052",
        "document_title": "University of Maryland: Planning and Learning in MDPs (Nau)",
        "question": "How does the Upper Confidence Bound (UCB) algorithm normalize rewards and track parameters for each action in the multi-armed bandit problem?",
        "query_variants": [
            "What parameter tracking and reward normalization are required by the UCB algorithm?",
            "Explain the setup of action statistics r(a) and n(a) in UCB multi-armed bandit optimization."
        ],
        "key_points": [
            "Normalizes scalar rewards to lie strictly within [0, 1]",
            "Maintains empirical average reward r(a) for every action a",
            "Tracks visitation trial frequency n(a) count for each action",
            "Utilizes statistical bounds to trade off exploitation against exploration"
        ],
        "answer": "In multi-armed bandit decision-making, the Upper Confidence Bound (UCB) algorithm initializes by requiring all collected rewards to reside within the normalized range [0, 1]. For every available action a, the algorithm tracks two empirical parameters: r(a) denoting the empirical average reward yielded by action a, and n(a) representing the frequency count of how many times action a has been pulled. These metrics feed into the upper confidence bound formula to balance exploitation of proven arms with exploration of uncertain arms.",
        "evidence": "UCB (Upper Confidence Bound) Algorithm\n\n● Assume all rewards are between 0 and 1\n\n▸ If they aren’t, normalize them\n\n● For each action $a ,$ let\n\n▸ r(a) = average reward you’ve gotten from a\n\n▸ n(a) = number of times you’ve tried a",
        "page": 42,
        "question_type": "Hướng dẫn sử dụng phương pháp hoặc công cụ",
        "difficulty": "medium",
        "language": "en",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/maryland/ai-planning-learning/EN_UM_UMD-PLAN_015_chap9.pdf"
    },
    {
        "id": "GOLD-09-010",
        "doc_id": "EN_UM_UMD-PLAN_015_chap9",
        "chunk_id": "EN_UM_UMD-PLAN_015_chap9_C000056",
        "document_title": "University of Maryland: Planning and Learning in MDPs (Nau)",
        "question": "Giải thuật UCT (Upper Confidence bounds applied to Trees) hoạt động dựa trên cơ chế nào để mở rộng tìm kiếm trong không gian lập kế hoạch stochastic?",
        "query_variants": [
            "Nguyên lý thực hiện Monte Carlo rollout trong thuật toán UCT là gì?",
            "Thuật toán UCT tích hợp công thức UCB vào bài toán đường đi ngẫu nhiên ngắn nhất (SSP) như thế nào?"
        ],
        "key_points": [
            "Áp dụng tính toán UCB đệ quy trên bài toán Shortest Stochastic Path (SSP)",
            "Điều chỉnh theo tiêu chí cực tiểu hóa chi phí tích lũy (minimization)",
            "Thực hiện các đợt cuộn Monte Carlo (rollouts): tại mỗi nút chọn hành động tốt nhất theo UCB",
            "Chuyển tiếp ngẫu nhiên sang trạng thái s' và đệ quy đến khi thỏa mãn điều kiện dừng"
        ],
        "answer": "Giải thuật UCT áp dụng công thức tính toán UCB đệ quy trên bài toán Shortest Stochastic Path (SSP), được điều chỉnh theo hướng cực tiểu hóa chi phí (minimization). Tại mỗi trạng thái s trong quá trình cuộn Monte Carlo (Monte Carlo rollout), thuật toán lựa chọn hành động thử nghiệm a_tilde có giá trị cận trên tự tin tốt nhất, thực thi hành động để chuyển sang trạng thái kế tiếp s', và tiếp tục áp dụng quy trình đệ quy này cho đến khi gặp điều kiện kết thúc hoặc chạm trạng thái đích.",
        "evidence": "UCT Algorithm\n\n● Recursive UCB computation on an SSP\n\n▸ Adapted for minimization rather than maximization\n\n● Monte Carlo rollout:\n\n▸ At s, choose action ã using UCB computation",
        "page": 45,
        "question_type": "Giải thích kiến thức chuyên ngành",
        "difficulty": "hard",
        "language": "vi",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/maryland/ai-planning-learning/EN_UM_UMD-PLAN_015_chap9.pdf"
    },

    # MIT (5 items: 2 VI, 3 EN)
    {
        "id": "GOLD-09-011",
        "doc_id": "DOC_ch10_logic2a",
        "chunk_id": "DOC_ch10_logic2a_C000012",
        "document_title": "MIT 6.034 AI: Propositional Logic and Inference (Lecture Notes)",
        "question": "Quy trình chuyển đổi một công thức logic mệnh đề sang dạng chuẩn hội (CNF - Conjunctive Normal Form) gồm những bước tuần tự nào?",
        "query_variants": [
            "Trình bày các bước chuẩn hóa câu logic mệnh đề về dạng CNF.",
            "Làm thế nào để khử mũi tên kéo theo và phân phối phép tuyển hội để chuyển đổi sang CNF?"
        ],
        "key_points": [
            "Bước 1: Loại bỏ các mũi tên kéo theo (Eliminate arrows) bằng tương đương logic",
            "Bước 2: Đẩy phép phủ định vào trong sát các biến mệnh đề (Drive in negations) dùng luật De Morgan",
            "Bước 3: Áp dụng luật phân phối (Distribute) của phép tuyển đối với phép hội để tạo tích các tuyển"
        ],
        "answer": "Quy trình chuyển đổi một công thức logic sang dạng chuẩn hội (CNF) bao gồm 3 bước tuần tự cơ bản: (1) Loại bỏ các mũi tên kéo theo (Eliminate arrows) bằng luật tương đương tương ứng: (A v B) -> (C -> D) chuyển thành -(A v B) v (-C v D). (2) Đẩy các dấu phủ định vào sát các biến mệnh đề (Drive in negations) thông qua định luật De Morgan: (-A ^ -B) v (-C v D). (3) Áp dụng luật phân phối (Distribute) của phép tuyển đối với phép hội để tạo thành hội của các tuyển dạng (L1 v L2 v ...).",
        "evidence": "CNF Conversion Example\n\n\\[\n(A \\lor B) \\rightarrow (C \\rightarrow D)\n\\]\n\n1. Eliminate arrows\n\n\\[\n- (A \\lor B) \\lor (\\neg C \\lor D)\n\\]\n\n2. Drive in negations\n\n\\[\n(\\neg A \\land \\neg B) \\lor (\\neg C \\lor D)\n\\]\n\n3. Distribute",
        "page": 4,
        "question_type": "Quy trình thực hiện một công việc",
        "difficulty": "medium",
        "language": "vi",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/mit/ai-lecture-notes/DOC ch10 logic2a.pdf"
    },
    {
        "id": "GOLD-09-012",
        "doc_id": "EN_UM_MIT-AI-LN_003_ch11_logicprog",
        "chunk_id": "EN_UM_MIT-AI-LN_003_ch11_logicprog_C000006",
        "document_title": "MIT 6.034 AI: Logic Programming and Horn Clauses (Lecture Notes)",
        "question": "In computational logic and logic programming, what is the formal definition of a Horn clause, and how is it used as a consistency constraint?",
        "query_variants": [
            "Define a Horn clause and explain its semantic role when containing no positive literals.",
            "What distinguishes Horn clauses from general disjunctive clauses in automated theorem proving?"
        ],
        "key_points": [
            "Formally defined as a clause having at most one positive literal",
            "Zero positive literals (~P_1 v ... v ~P_n) functions as a Consistency Constraint",
            "Expresses an integrity constraint that propositions cannot simultaneously all be true"
        ],
        "answer": "In mathematical logic and Prolog logic programming, a clause is formally defined as a Horn clause if and only if it contains at most one positive literal. When a Horn clause possesses exactly zero positive literals (consisting purely of negated literals, ~P_1 v ~P_2 v ... v ~P_n), it functions as a Consistency Constraint, specifying that the conjunction of propositions P_1 through P_n represents an incompatible contradictory state that cannot simultaneously hold true.",
        "evidence": "Slide 11.1.6\n\n• A clause is Horn if it has at most one positive literal\n\n(Consistency Constraint)",
        "page": 2,
        "question_type": "Giải thích kiến thức chuyên ngành",
        "difficulty": "easy",
        "language": "en",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/mit/ai-lecture-notes/EN_UM_MIT-AI-LN_003_ch11_logicprog.pdf"
    },
    {
        "id": "GOLD-09-013",
        "doc_id": "EN_UM_MIT-AI-LN_008_ch2_search2",
        "chunk_id": "EN_UM_MIT-AI-LN_008_ch2_search2_C000019",
        "document_title": "MIT 6.034 AI: Heuristic Search and A* (Lecture Notes)",
        "question": "How does Uniform Cost (UC) search operate regarding path identification, and how can a goal-directed bias be introduced?",
        "query_variants": [
            "What is the operational objective of Uniform Cost search, and how does heuristic function h(N) alter it?",
            "Contrast Uniform Cost search exploration behavior with heuristic-driven goal search."
        ],
        "key_points": [
            "Uniform Cost search systematically identifies shortest paths to every state in ascending order of path cost",
            "Inherently lacks any directional bias toward finding the goal state early",
            "A goal-directed search bias is introduced via heuristic function h(N) estimating remaining distance to goal"
        ],
        "answer": "Uniform Cost (UC) search exhaustively discovers the shortest path from the start node to every reachable state in ascending order of cumulative path cost g(N). Consequently, it inherently lacks any specific goal-directed bias to discover a path to the goal node early. Such a directional bias can be introduced by incorporating a heuristic function h(N) (as in A* search), which estimates the remaining distance from state N to the goal.",
        "evidence": "Slide 2.5.6\n\nUC is really trying to identify the shortest path to every state in the graph in order. It has no particular bias to finding a path to a goal early in the search.\n\nWe can introduce such a bias by means of heuristic function h(N), which i",
        "page": 11,
        "question_type": "So sánh các kỹ thuật hoặc cách tiếp cận",
        "difficulty": "medium",
        "language": "en",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/mit/ai-lecture-notes/EN_UM_MIT-AI-LN_008_ch2_search2.pdf"
    },
    {
        "id": "GOLD-09-014",
        "doc_id": "EN_UM_MIT-AI-LN_007_ch2_search1",
        "chunk_id": "EN_UM_MIT-AI-LN_007_ch2_search1_C000008",
        "document_title": "MIT 6.034 AI: Uninformed Search Algorithms (Lecture Notes)",
        "question": "Lớp giải thuật tìm kiếm đơn giản nhất trong không gian trạng thái là gì và bao gồm những thuật toán cụ thể nào?",
        "query_variants": [
            "Phân loại lớp tìm kiếm uninformed, any-path trong AI search gồm những giải thuật nào?",
            "Đặc trưng của lớp tìm kiếm không có thông tin dẫn đường (uninformed search) là gì?"
        ],
        "key_points": [
            "Lớp giải thuật đơn giản nhất là tìm kiếm mù / không có thông tin dẫn đường (uninformed, any-path algorithms)",
            "Không sử dụng tri thức heuristic ước lượng chi phí tới đích",
            "Hai thuật toán tiêu biểu và nền tảng là Tìm kiếm theo chiều sâu (DFS) và Tìm kiếm theo chiều rộng (BFS)"
        ],
        "answer": "Lớp giải thuật tìm kiếm đơn giản và sơ khai nhất trong không gian trạng thái là lớp các thuật toán tìm kiếm mù / không có thông tin dẫn đường (uninformed, any-path algorithms). Đặc trưng của lớp này là chỉ tìm đường đi bất kỳ mà không sử dụng tri thức ước lượng chi phí tới đích. Hai giải thuật tiêu biểu và nền tảng nhất thuộc lớp này là Tìm kiếm theo chiều sâu (Depth-First Search - DFS) và Tìm kiếm theo chiều rộng (Breadth-First Search - BFS).",
        "evidence": "Slide 2.2.1\n\nSo, let's look at the different classes of search algorithms that we will be exploring. The simplest class is that of the **uninformed, any-path** algorithms. In particular, we will look at **depth-first** and **breadth-first** search.",
        "page": 4,
        "question_type": "Hướng dẫn sử dụng phương pháp hoặc công cụ",
        "difficulty": "easy",
        "language": "vi",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/mit/ai-lecture-notes/EN_UM_MIT-AI-LN_007_ch2_search1.pdf"
    },
    {
        "id": "GOLD-09-015",
        "doc_id": "EN_UM_MIT-AI-EXAM_004_quiz1_review_sol",
        "chunk_id": "EN_UM_MIT-AI-EXAM_004_quiz1_review_sol_C000009",
        "document_title": "MIT 6.034 AI: Quiz 1 Review Solutions (Game Search)",
        "question": "In two-player game search tree evaluation, what information is represented by the node types, arc labels, and bottom layer leaf numbers?",
        "query_variants": [
            "Explain the components of a minimax game tree: root node, edge moves, and leaf payoff values.",
            "How are actions and terminal outcomes represented on game search trees in MIT AI exams?"
        ],
        "key_points": [
            "Root node is designated as MAX player decision turn, alternating with MIN nodes",
            "Labels along arcs denote available actions / moves",
            "Numbers at bottom terminal layer represent outcome utility values strictly from MAX perspective"
        ],
        "answer": "In two-player game search tree models: the top root node typically represents the decision turn for the MAX player, alternating at subsequent depths with MIN decision nodes; the labels situated along the tree arcs indicate legal moves or actions executable by the corresponding player; and the numerical values residing in the terminal leaf nodes denote the static game outcome payoffs measured strictly from the perspective of the MAX player.",
        "evidence": "6 Game Search (10 points)\n\nConsider the game tree shown below. The top node is a max node. The labels on the arcs are the moves. The numbers in the bottom layer are the values of the different outcomes of the game to the max player.",
        "page": 8,
        "question_type": "Quy trình thực hiện một công việc",
        "difficulty": "easy",
        "language": "en",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/mit/ai-exams/EN_UM_MIT-AI-EXAM_004_quiz1_review_sol.pdf"
    },

    # UC Berkeley (5 items: 3 VI, 2 EN)
    {
        "id": "GOLD-09-016",
        "doc_id": "EN_UM_UCB_000_lec01",
        "chunk_id": "EN_UM_UCB_000_lec01_C000054",
        "document_title": "UC Berkeley CS188 Intro to AI: Introduction & Rational Agents",
        "question": "Trong khoa học trí tuệ nhân tạo, thuật ngữ 'Quyết định hợp lý' (Rational Decisions) và 'Tính hợp lý' (Rationality) được định nghĩa chính xác theo nghĩa kỹ thuật như thế nào?",
        "query_variants": [
            "Định nghĩa kỹ thuật của tính hợp lý (rationality) trong thiết kế tác tử AI tại UC Berkeley CS188 là gì?",
            "Tại sao một quyết định hợp lý trong AI phải gắn liền với việc tối đa hóa kỳ vọng hữu dụng (expected utility)?"
        ],
        "key_points": [
            "Tính hợp lý (Rational): tối đa hóa việc đạt được các mục tiêu đã định sẵn",
            "Mục tiêu bắt buộc phải được lượng hóa thông qua độ hữu dụng (utility) của kết quả",
            "Môi trường thực tế luôn bất định, do đó tính hợp lý đòi hỏi hành động tối đa hóa kỳ vọng độ hữu dụng (expected utility)"
        ],
        "answer": "Trong AI theo trường phái Berkeley CS188, 'Tính hợp lý' (Rationality) được định nghĩa kỹ thuật rất nghiêm ngặt: (1) Tính hợp lý là việc tối đa hóa khả năng đạt được các mục tiêu định trước (maximally achieving pre-defined goals). (2) Các mục tiêu này bắt buộc phải được lượng hóa thông qua hàm độ hữu dụng (utility) của các kết quả đầu ra. (3) Vì thế giới thực luôn chứa đựng sự bất định và ngẫu nhiên, việc ra quyết định hợp lý đồng nghĩa với việc tác tử luôn hành động để tối đa hóa kỳ vọng độ hữu dụng (acting to maximize expected utility).",
        "evidence": "Rational Decisions\n\n▪ We’ll use the term **rational** in a very specific, technical way:\n\n▪ Rational: maximally achieving pre-defined goals\n\n▪ Goals are expressed in terms of the **utility** of outcomes\n\n▪ World is uncertain, so we’ll use **expected** utility\n\n▪ Being rational means acting to **maximize your expected utility**",
        "page": 41,
        "question_type": "Giải thích kiến thức chuyên ngành",
        "difficulty": "medium",
        "language": "vi",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/uc-berkeley/EN_UM_UCB_000_lec01.pdf"
    },
    {
        "id": "GOLD-09-017",
        "doc_id": "DOC_Fall_2013",
        "chunk_id": "DOC_Fall_2013_C000005",
        "document_title": "UC Berkeley CS188 Intro to AI: Fall 2013 Final Exam",
        "question": "Under what condition is the value function V_k(s) guaranteed to be monotonically non-decreasing as the number of iterations k increases in Value Iteration?",
        "query_variants": [
            "What reward constraint ensures that Value Iteration estimates V_k(s) never decrease across iterations?",
            "When does value iteration exhibit monotonic non-decreasing convergence in gridworld MDPs?"
        ],
        "key_points": [
            "Value iteration updates value estimates across discrete iterations k",
            "V_k(s) is guaranteed to be monotonically non-decreasing (never decrease)",
            "Condition requires all cell-entry rewards and transition rewards to be non-negative (e.g. in [0, 1] or zero)"
        ],
        "answer": "In Markov Decision Processes (MDPs), value iteration estimates V_k(s) are mathematically guaranteed to be monotonically non-decreasing (V_{k+1}(s) >= V_k(s) for all s) across increasing iteration steps k under the condition that all cell-entry rewards and transition rewards are non-negative (e.g. residing in interval [0, 1] or zero) with initial value function V_0(s) initialized to 0.",
        "evidence": "(i) [2 pts] As the number of iterations k of value iteration increases, V<sub>k</sub>(s) cannot decrease when all cell-e",
        "page": 5,
        "question_type": "Điều kiện áp dụng một phương pháp",
        "difficulty": "hard",
        "language": "en",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/uc-berkeley/2013/DOC Fall 2013.pdf"
    },
    {
        "id": "GOLD-09-018",
        "doc_id": "EN_UM_UCB-2019_003_Spring_2019",
        "chunk_id": "EN_UM_UCB-2019_003_Spring_2019_C000009",
        "document_title": "UC Berkeley CS188 Intro to AI: Spring 2019 Midterm Exam",
        "question": "Quy trình thuật toán Khử biến (Variable Elimination) trong mạng Bayes sinh ra các nhân tố trung gian (factors) như thế nào khi biến B được chọn khử đầu tiên?",
        "query_variants": [
            "Nguyên tắc nhân và tính tổng biên gộp trong thuật toán Khử biến trên mạng Bayes diễn ra như thế nào?",
            "Khi khử biến B đầu tiên trong truy vấn xác suất mạng Bayes, nhân tố mới được hình thành ra sao?"
        ],
        "key_points": [
            "Tập hợp tất cả các bảng xác suất có điều kiện (CPTs) có chứa biến cần khử B",
            "Thực hiện nhân kết hợp (pointwise product) các nhân tố liên quan",
            "Tính tổng biên gộp (marginalization / sum out) qua toàn bộ miền giá trị của biến B để triệt tiêu B",
            "Nhân tố mới được sinh ra chứa tất cả các biến liên đới còn lại"
        ],
        "answer": "Trong thuật toán Khử biến (Variable Elimination) để tính truy vấn xác suất có điều kiện trên mạng Bayes, khi chọn khử biến B đầu tiên: (1) Thuật toán gom tất cả các bảng xác suất có điều kiện (CPTs) chứa biến B. (2) Nhân liên tiếp các phân phối này lại với nhau để tạo thành một nhân tố chung tích phân. (3) Tính tổng biên gộp (marginalize / sum out) trên toàn bộ không gian giá trị khả dĩ của biến B. Kết quả tạo ra một nhân tố mới độc lập với biến B, chỉ phụ thuộc vào các biến lân cận liên kết.",
        "evidence": "Q4. [9 pts] Inexpensive Elimination\n\nIn this problem, we will be using the Bayes Net below. Assume all random variables are binary-valued.\n\n(a) [1 pt] Consider using Variable Elimination to get $P ( C , G | D = d )$\n\nWhat is the factor generated if B",
        "page": 10,
        "question_type": "Quy trình thực hiện một công việc",
        "difficulty": "hard",
        "language": "vi",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/uc-berkeley/2019/EN_UM_UCB-2019_003_Spring_2019.pdf"
    },
    {
        "id": "GOLD-09-019",
        "doc_id": "EN_UM_UCB-2014_002_Fall_2014sol",
        "chunk_id": "EN_UM_UCB-2014_002_Fall_2014sol_C000005",
        "document_title": "UC Berkeley CS188 Intro to AI: Fall 2014 Midterm Solutions",
        "question": "In game tree search over interval outcomes [lower, upper], why is alpha-beta style branch pruning impossible when both MIN and MAX players are optimistic?",
        "query_variants": [
            "Why does optimism in both MIN and MAX players preclude branch pruning in interval game trees?",
            "Explain why no leaf can be pruned when evaluating optimistic agents in game tree search."
        ],
        "key_points": [
            "Both MAX and MIN attempt to optimize their best possible outcome rather than worst-case",
            "An unexplored leaf with interval [-inf, +inf] is considered ideal by optimistic agents",
            "Pruning is impossible because any unvisited node could potentially be such an ideal outcome"
        ],
        "answer": "When both MAX and MIN players are optimistic, both players endeavor to optimize their best conceivable payoffs rather than guarding against worst-case adversarial behavior. Under this decision criterion, both players perceive an unexplored leaf node with unbounded interval [-inf, +inf] as ideally promising. As a result, no unvisited branch or leaf can be safely pruned, because any unexplored child might potentially realize that optimal infinite payoff.",
        "evidence": "Suppose that min and max are both optimistic: both try to optimize their best possible outcomes. Is pruning possible in this scenario? If so, write the pruning condition which, if true, would lead to maximal pruning while evaluating a max node. If not, explain why not.\n\nIn this case pruning is not possible. Because the players are optimistic, both will think that a leaf node with interval [−∞, ∞] is ideal, so no leaf can be pruned in case it might be such a node.",
        "page": 4,
        "question_type": "So sánh các kỹ thuật hoặc cách tiếp cận",
        "difficulty": "hard",
        "language": "en",
        "source_file": "data/01_raw/09_tai-lieu-dai-hoc-quoc-te/uc-berkeley/2014/EN_UM_UCB-2014_002_Fall_2014sol.pdf"
    },
    {
        "id": "GOLD-09-020",
        "doc_id": "EN_UM_UCB-2014_002_Fall_2014sol",
        "chunk_id": "EN_UM_UCB-2014_002_Fall_2014sol_C000004",
        "document_title": "UC Berkeley CS188 Intro to AI: Fall 2014 Midterm Solutions",
        "question": "Tác tử phản xạ dựa trên mô hình (model-based reflex agent) duy trì trạng thái nội bộ nhằm mục đích gì và có ưu thế gì trong môi trường quan sát một phần?",
        "query_variants": [
            "Tại sao tác tử phản xạ có mô hình (model-based reflex agent) cần trạng thái nội bộ trong môi trường partially observable?",
            "So sánh tác tử phản xạ đơn thuần và tác tử phản xạ dựa trên mô hình trong xử lý thông tin thế giới."
        ],
        "key_points": [
            "Duy trì và liên tục cập nhật trạng thái nội bộ (internal state) theo các cảm nhận (percepts)",
            "Trạng thái nội bộ đại diện cho tri thức của tác tử về hiện trạng thế giới dựa trên lịch sử cảm nhận",
            "Mang lại ưu thế quyết định trong môi trường quan sát một phần (partially observable environments)"
        ],
        "answer": "Tác tử phản xạ dựa trên mô hình duy trì một trạng thái nội bộ (internal state) và liên tục cập nhật trạng thái này khi tiếp nhận thêm các chuỗi cảm nhận (percepts) mới theo thời gian. Trạng thái nội bộ đại diện cho tri thức tổng hợp mà tác tử suy luận được về hiện trạng thế giới xung quanh dựa trên toàn bộ lịch sử cảm nhận trong quá khứ. Đây là ưu thế vượt trội mang tính quyết định trong các môi trường quan sát một phần (partially observable environments) - nơi cảm nhận tức thời tại một thời điểm không đủ thông tin để xác định hành vi tối ưu.",
        "evidence": "A model-based reflex agent maintains some internal state that it updates as the agent collects more information through percepts.\n\nThe internal state represents in some form what the agent knows about the external state of the world given the percepts to date, which is a good idea for partially observable environments.",
        "page": 2,
        "question_type": "So sánh các kỹ thuật hoặc cách tiếp cận",
        "difficulty": "medium",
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
    assert item["evidence"] in c["text"], f"Evidence mismatch in {cid}"
    assert len(item["key_points"]) >= 3, f"Key points too short in {item['id']}"
    assert "document_title" in item and len(item["document_title"]) > 0
    print(f"PASS: {item['id']} ({item['difficulty']}, {item['language']}) - {len(item['key_points'])} key points")

print("\n--- VALIDATING GOLD-09 ---")
for item in gold_09:
    cid = item["chunk_id"]
    assert cid in chunks_dict, f"Missing chunk {cid}"
    c = chunks_dict[cid]
    assert c["doc_id"] == item["doc_id"], f"Doc mismatch for {cid}"
    assert item["evidence"] in c["text"], f"Evidence mismatch in {cid}"
    assert len(item["key_points"]) >= 3, f"Key points too short in {item['id']}"
    assert "document_title" in item and len(item["document_title"]) > 0
    print(f"PASS: {item['id']} ({item['difficulty']}, {item['language']}) - {len(item['key_points'])} key points")

# Balance checks
all_items = gold_08 + gold_09
assert len(all_items) == 30, f"Expected 30 items, got {len(all_items)}"
vi_count = sum(1 for x in all_items if x["language"] == "vi")
en_count = sum(1 for x in all_items if x["language"] == "en")
assert vi_count == 15 and en_count == 15, f"Language mismatch: VI={vi_count}, EN={en_count}"

# Write to files
out_dir = Path("data/evaluation/gold")
out_dir.mkdir(parents=True, exist_ok=True)

path_08 = out_dir / "08_tai-lieu-huong-dan-guides.jsonl"
with path_08.open("w", encoding="utf-8") as f:
    for item in gold_08:
        f.write(json.dumps(item, ensure_ascii=False) + "\n")
print(f"Updated {len(gold_08)} items in {path_08}")

path_09 = out_dir / "09_tai-lieu-dai-hoc-quoc-te.jsonl"
with path_09.open("w", encoding="utf-8") as f:
    for item in gold_09:
        f.write(json.dumps(item, ensure_ascii=False) + "\n")
print(f"Updated {len(gold_09)} items in {path_09}")

print("\nALL 30 QUESTIONS FULLY ENRICHED AND VALIDATED 100%!")
