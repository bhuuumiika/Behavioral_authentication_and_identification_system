# Behavioral Biometrics Continuous Authentication System

A multimodal behavioral biometrics system for continuous, adaptive authentication on shared Windows computers. The system continuously analyzes user interaction patterns to determine whether the current behavior matches an enrolled user's behavioral profile.

## Overview

Traditional authentication verifies a user mainly at login. This project extends authentication beyond the initial login by continuously monitoring behavioral signals and detecting deviations from the enrolled user's normal interaction patterns.

The system collects behavioral telemetry such as:

- Keystroke dynamics
- Mouse movement and interaction patterns
- Application usage behavior
- Other user-interaction signals

The collected telemetry is transformed into feature vectors and processed independently for each available modality.

## Methodology

The main authentication pipeline is:

**Passive Telemetry Collection → Feature Extraction → AMI-Based Feature Selection → Per-Modality Anomaly Detection → Confidence Scoring → Reliability Filtering → Weighted Score Fusion → Risk Assessment → Authentication Action → Trusted-Data Retraining**

### 1. Passive Telemetry Collection
Behavioral interaction data is collected continuously from the desktop environment without requiring repeated user interaction.

### 2. Feature Selection
Adjusted Mutual Information (AMI) is used to identify informative behavioral features and reduce the influence of less useful or noisy features.

### 3. Per-Modality Anomaly Detection
Each behavioral modality is analyzed independently. Isolation Forest is used to identify behavior that deviates from the enrolled user's normal profile.

When there are insufficient samples for stable Isolation Forest training, the system can fall back to a statistical profile model based on feature mean and standard deviation.

### 4. Confidence and Reliability
Each modality produces a confidence/anomaly score. Reliability filtering helps prevent weak or unavailable modalities from disproportionately affecting authentication decisions.

### 5. Weighted Score Fusion
Available modality scores are combined using weighted fusion to produce an overall behavioral assessment.

### 6. Risk-Based Authentication
The combined assessment is mapped to risk levels. Depending on the risk, the system can maintain normal operation, request additional verification, issue warnings, or take protective action.

### 7. Trusted-Data Retraining
Behavior that is considered sufficiently trustworthy can be used for controlled model updates, allowing behavioral profiles to adapt over time while reducing the risk of model poisoning.

## Key Features

- Continuous behavioral authentication
- Multimodal behavioral analysis
- Keystroke dynamics
- Mouse dynamics and interaction analysis
- Application usage analysis
- AMI-based feature selection
- Isolation Forest anomaly detection
- Statistical fallback for limited training data
- Modality-level confidence scoring
- Reliability filtering
- Weighted multimodal score fusion
- Risk-based authentication decisions
- Personalized behavioral profiles
- Controlled model retraining
- Shared-computer authentication support

## System Architecture

The project separates the desktop client from the backend authentication and machine-learning logic.

**Electron Desktop Client**
- Collects desktop/user interaction telemetry
- Communicates with the backend
- Provides the desktop application interface

**Python/FastAPI Backend**
- Receives telemetry
- Performs feature processing
- Manages behavioral models
- Performs authentication analysis
- Handles risk assessment and authentication decisions

**Data Layer**
- SQLite
- SQLAlchemy

## Technology Stack

| Component | Technology |
|---|---|
| Desktop Client | Electron |
| Backend | Python, FastAPI |
| Machine Learning | Scikit-learn |
| Anomaly Detection | Isolation Forest |
| Feature Selection | Adjusted Mutual Information (AMI) |
| Database | SQLite, SQLAlchemy |
| Testing | Pytest |

## Project Structure

The exact structure may vary as development continues, but the main components are organized around the desktop client, backend services, machine-learning components, and tests.

```text
behavioral-authentication-system/
├── backend/
│   ├── ...
│   └── tests/
├── electron/
│   ├── ...
│   └── ...
├── docs/
│   └── ...
├── requirements.txt
├── package.json
├── package-lock.json
├── README.md
├── .gitignore
└── LICENSE
```

## Installation

### Python Environment

Python 3.12 is recommended for the current project environment.

Create or activate your Python environment and install the dependencies:

```bash
pip install -r requirements.txt
```

### Electron Dependencies

From the Electron/client directory, install the Node.js dependencies:

```bash
npm install
```

## Running the System

Start the Python backend using the project's configured FastAPI/UVicorn entry point.

Then start the Electron desktop client using the project's configured npm start command.

> The exact commands may depend on the current project structure and configuration.

## Testing

The project uses Pytest for automated verification.

Run the complete test suite with:

```bash
pytest
```

Individual tests can also be executed by specifying their path, for example:

```bash
pytest backend/tests/ -v
```

## Data and Privacy

Behavioral telemetry, enrollment data, databases, generated models, and other user-specific data should not be committed to a public repository.

This repository is intended to contain the source code and documentation. Real user behavioral data should remain local or be handled according to appropriate privacy and research requirements.

## Research Focus

This project explores:

- Continuous authentication
- Behavioral biometrics
- Multimodal authentication
- Anomaly detection
- Information-theoretic feature selection
- Behavioral profile modeling
- Confidence-based score fusion
- Risk-adaptive authentication
- Shared-computer security

## Evaluation

The system can be evaluated using standard authentication and classification metrics, including:

- False Acceptance Rate (FAR)
- False Rejection Rate (FRR)
- Equal Error Rate (EER)
- Accuracy
- Precision
- Recall
- F1-score

Evaluation should be performed using separate enrollment/training and testing data to avoid overly optimistic results.

## Limitations

As a research prototype, performance depends on the amount and quality of behavioral data available for each user and modality. Behavioral patterns can also vary with context, applications, workload, fatigue, and changes in interaction habits.

## Future Work

Potential improvements include:

- Larger and more diverse evaluation datasets
- More advanced temporal/deep-learning models
- Improved cross-application behavioral modeling
- Adaptive modality weighting
- Stronger adversarial and model-poisoning evaluation
- More extensive user-independent benchmarking
- Privacy-preserving behavioral data processing

## License

This project is licensed under the MIT License. See the `LICENSE` file for details.
