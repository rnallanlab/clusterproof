# Technical learning paths

Hands-on paths for the technologies ClusterProof is built on. Look up unfamiliar terms in the
[tech guide](../engineering/tech-guide.md) glossary.

Six paths, ordered to match the [12-week build plan](../engineering/build-plan.md). Paths 1 to 3 overlap with phase 1 of the build; 4 and 5 with phases 2 and 3; path 6 is for months 7 to 9. Each path ends with a hands-on milestone, so you learn by building ClusterProof rather than by reading alone. Most resources are free.

### Path 1: Refresh the foundations (weeks 1–3)

Goal: comfortable with modern Linux, containers and Python tooling again.

1.  Linux command line: [The Linux Command Line](https://linuxcommand.org/tlcl.php), a free book; skim what you know, focus on processes, networking and shell scripting

2.  Containers: [Docker's getting started guide](https://docs.docker.com/get-started/)

3.  Modern Python: [uv](https://docs.astral.sh/uv/), [Pydantic](https://docs.pydantic.dev), [pytest](https://docs.pytest.org)

**Done when:** you've packaged a small Python command-line tool, with tests, as a container image.

### Path 2: Kubernetes and Slurm (weeks 2–6)

Goal: run the same job on Kubernetes and on Slurm, and understand what each is doing.

1.  [Kubernetes Basics tutorial](https://kubernetes.io/docs/tutorials/kubernetes-basics/), then the [kind quick start](https://kind.sigs.k8s.io/docs/user/quick-start/) and [Helm quickstart](https://helm.sh/docs/intro/quickstart/)

2.  Optional deep dive: [Kubernetes the Hard Way](https://github.com/kelseyhightower/kubernetes-the-hard-way), which builds a cluster by hand so nothing is magic

3.  Optional credential: the [CKA certification](https://training.linuxfoundation.org/certification/certified-kubernetes-administrator-cka/), already in your main learning plan

4.  Slurm: the [user quick start](https://slurm.schedmd.com/quickstart.html) and [administrator quick start](https://slurm.schedmd.com/quickstart_admin.html), practiced on [slurm-docker-cluster](https://github.com/giovtorres/slurm-docker-cluster)

**Done when:** one ClusterProof test runs both as a Kubernetes Job and as a Slurm batch job in your lab.

### Path 3: GPUs and NVIDIA's management stack (weeks 3–8)

Goal: read GPU health data fluently and know what each fault looks like.

1.  [An Even Easier Introduction to CUDA](https://courses.nvidia.com/courses/course-v1:DLI+T-AC-01+V1/about): free, about 1 hour, for the basic picture of how GPUs work

2.  Optional depth: chapters 1–6 of *Programming Massively Parallel Processors*

3.  Reference docs to work through: [nvidia-smi](https://docs.nvidia.com/deploy/nvidia-smi/index.html), [NVML API](https://docs.nvidia.com/deploy/nvml-api/index.html), the [DCGM user guide](https://docs.nvidia.com/datacenter/dcgm/latest/user-guide/index.html) (especially the diagnostics chapter), and NVIDIA's [Xid error reference](https://docs.nvidia.com/deploy/xid-errors/index.html)

4.  How customers deploy GPUs on Kubernetes: the [GPU Operator docs](https://docs.nvidia.com/datacenter/cloud-native/gpu-operator/latest/)

5.  Your simulator: [Mokka's docs and demos](https://nvidia.github.io/k8s-test-infra/)

**Done when:** you can explain every section of nvidia-smi -q output, and you've planted and caught faults F1 to F4 in Mokka.

### Path 4: Cluster networking and collective communication (weeks 5–9)

Goal: understand how GPUs talk across servers, and read network benchmark output.

1.  NVIDIA Academy's free [InfiniBand Essentials](https://academy.nvidia.com/en/course/infiniband-essentials/?cm=244) course (about 1.5 hours) and its free [RoCE from A to Z](https://academy.nvidia.com/en/training-by-format/) course

2.  The [NCCL user guide](https://docs.nvidia.com/deeplearning/nccl/user-guide/docs/index.html), then nccl-tests' [performance notes](https://github.com/NVIDIA/nccl-tests/blob/master/doc/PERFORMANCE.md), which explain bus bandwidth vs. algorithm bandwidth

3.  [perftest](https://github.com/linux-rdma/perftest) for per-link InfiniBand and RoCE tests

4.  Real-world practice: Together AI's [guide to testing large GPU clusters](https://together.ai/blog/a-practitioners-guide-to-testing-and-running-large-gpu-clusters-for-training-generative-ai-models) and section 3.3.4 of Meta's [Llama 3 paper](https://arxiv.org/pdf/2407.21783) on failures at scale

**Done when:** you can read nccl-tests output and explain bus bandwidth, and your replay shims for faults F8 and F9 work.

### Path 5: Observability and reporting (weeks 7–9)

Goal: live dashboards and a professional report.

1.  [Prometheus getting started](https://prometheus.io/docs/prometheus/latest/getting_started/) and [Grafana tutorials](https://grafana.com/tutorials/)

2.  [dcgm-exporter](https://github.com/NVIDIA/dcgm-exporter), pointed at Mokka's simulated GPUs

3.  WeasyPrint's documentation, for turning HTML reports into PDFs

**Done when:** a Grafana dashboard shows simulated GPU temperatures and power, and ClusterProof produces a PDF report.

### Path 6: The physical data center (months 7–9, optional)

Goal: talk credibly with facility teams about power and cooling.

1.  [Uptime Institute's Tier overview](https://uptimeinstitute.com/tiers)

2.  Schneider Electric's free data center white papers on power, cooling and PUE (search for their data center white paper library)

3.  [NVIDIA DGX SuperPOD documentation](https://docs.nvidia.com/dgx-superpod/), to see how a reference AI cluster is designed end to end

4.  Optional credential: NVIDIA's [AI Infrastructure & Operations Fundamentals](https://academy.nvidia.com/en/training-by-topic) course and certification ($150)

**Done when:** you can read a reference cluster design and explain its power, cooling and network choices.
