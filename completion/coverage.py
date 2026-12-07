from dataclasses import dataclass

from station.receipts import Receipt


@dataclass(frozen=True)
class CoverageResult:
    missing: tuple[tuple[str, str], ...]
    receipts: tuple[Receipt, ...]


def calculate_coverage(plan, receipts):
    missing = []
    covered = []
    for placement in plan.placements:
        receipt = receipts.get(placement.key)
        if receipt is None or receipt.visit != plan.visit or receipt.key != placement.key:
            missing.append(placement.key)
        else:
            covered.append(receipt)
    return CoverageResult(tuple(missing), tuple(covered))
