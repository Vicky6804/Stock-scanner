"""Immutable statistical settings declared before source executions."""
import json
from pathlib import Path
import platform

import numpy as np

from app.quant.portfolio_ledger import LedgerError, digest
from app.quant.studentized_mean import STUDENTIZED_ENGINE, StudentizedMeanPlan

PROTOCOL_ENGINE = 'predeclared-studentized-mean-protocol/1'
CERTIFICATE = Path(__file__).resolve().parents[2] / 'docs' / 'studentized_mean_validation.json'


def numerical_environment():
    return dict(python=platform.python_version(), numpy=np.__version__, generator='PCG64')


def preflight_protocol(plan, candidate_count, native_returns):
    if plan is not None and candidate_count * plan.replicates * native_returns * (plan.hac_lags + 1) > 500000000:
        raise LedgerError('Predeclared statistical work exceeds500million observation-lag products; adjust the complete plan before source execution')


def bind_protocol(plan):
    certificate = json.loads(CERTIFICATE.read_text(encoding='utf-8'))
    if certificate.get('status') != 'verified_declared_synthetic_checks' or certificate.get('engine') != STUDENTIZED_ENGINE:
        raise LedgerError('A verified certificate for the current statistical engine is required')
    if certificate.get('simultaneous_checks') != 40:
        raise LedgerError('Statistical validation certificate scope differs')
    body = dict(engine=PROTOCOL_ENGINE, math_engine=STUDENTIZED_ENGINE, plan=plan.model_dump(mode='json'),
                validation_certificate=certificate, validation_certificate_hash=digest(certificate),
                numerical_environment=numerical_environment(),
                scope='Conditional native-mean research; synthetic validation has limited scope and does not certify a market profit probability')
    return dict(body, protocol_hash=digest(body))


def verify_protocol(binding):
    body = {k:v for k, v in binding.items() if k != 'protocol_hash'}
    if binding.get('protocol_hash') != digest(body):
        raise LedgerError('Accepted inference protocol differs from its immutable identity')
    if binding.get('engine') != PROTOCOL_ENGINE or binding.get('math_engine') != STUDENTIZED_ENGINE:
        raise LedgerError('Statistical engines changed; preserve accepted evidence and declare a new source protocol')
    if binding.get('numerical_environment') != numerical_environment():
        raise LedgerError('Numerical environment changed since source acceptance; exact statistical replay cannot be claimed')
    certificate = binding.get('validation_certificate', {})
    if binding.get('validation_certificate_hash') != digest(certificate) or certificate.get('engine') != STUDENTIZED_ENGINE or certificate.get('status') != 'verified_declared_synthetic_checks':
        raise LedgerError('Accepted statistical validation evidence differs')
    return StudentizedMeanPlan.model_validate(binding['plan'])
