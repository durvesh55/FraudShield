# Models

FraudShield can run a machine-learning model beside its rules. The model's output is shown separately and never changes the 0 to 100 risk score, so every score remains explainable.

The code is in the backend, because training and live scoring must compute features in the same way:

| File | Purpose |
|---|---|
| [features.py](../backend/app/ml/features.py) | The twelve inputs |
| [training.py](../backend/app/ml/training.py) | Training and evaluation |
| [inference.py](../backend/app/ml/inference.py) | Loading a model and scoring with it |

## Algorithms

| | Isolation Forest | Logistic Regression |
|---|---|---|
| Learns from | All scored payments, without labels | Payments labelled fraud or normal |
| Answers | How unusual is this payment? | How much does it resemble past fraud? |
| Needs | 200 scored payments | Also 30 fraud and 100 normal labels in the training period |

Training is refused below these minimums.

## Inputs

Amount; amount and daily value against the account's own usual; payments in the last hour; age of the payee; payees added in the last day; failed sign-ins in the last hour; new device; new network address; time of day; and a recent password reset. Names, locations and account numbers are not used.

## Labels

An analyst's resolution of an alert comes first: true positive is fraud, false positive and benign are normal. Otherwise the simulator's own label is used. Payments with neither have no label.

## Evaluation

The newest 30% of payments are held back from training and used to measure precision, recall and false positives. If that period lacks either fraud or normal examples, FraudShield says so instead of showing a figure.

Results appear under Fraud Detection, on the Anomaly models tab, for each version you train. None are quoted here, because the demo data is synthetic: figures from it show that the pipeline works, not that it would catch real fraud.

## Limits

- The output is a relative indicator, not a probability of fraud. The 0.5 threshold is not tuned to any bank's costs.
- Analysts mostly label payments that raised an alert, so labels lean towards what the rules already find.
- Nothing watches for drift. Retrain and compare versions regularly.
- Fairness between customer groups has not been assessed.

## Use

Someone with the Security Manager or Admin role trains a version and then activates it. One version of each algorithm can be active. Both actions are audited.

Model files are stored outside git, in the data folder. Their SHA-256 is checked before loading; if a file is missing or altered, scoring continues with the rules alone.
