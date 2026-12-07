"""Build the fixed close document for a visit whose two registrations were merged.

The primary registration carries the union of both registrations' required
projects; the common project occupies exactly one merged line.  Lines are
ordered by the first appearance of their merged member-project in the original
orchestration.  Original receipts keep their original member/station/order.
"""
from dataclasses import asdict


def _receipt_dict(receipt):
    return asdict(receipt)


def build_merged_document(plan, merge, number, receipts_by_key):
    primary = merge.primary
    duplicate = merge.duplicate
    common_project = merge.project

    merged_projects = {}
    other_lines = []
    for position, placement in enumerate(plan.placements):
        key = placement.key
        if placement.member in (primary, duplicate):
            entry = merged_projects.get(placement.project)
            if entry is None:
                merged_projects[placement.project] = {
                    'project': placement.project,
                    'position': position,
                    'owners': [key],
                }
            else:
                if position < entry['position']:
                    entry['position'] = position
                entry['owners'].append(key)
        else:
            other_lines.append({
                'member': placement.member,
                'project': placement.project,
                'position': position,
                'owners': [key],
            })

    lines = [
        {'member': primary, 'project': entry['project'], 'position': entry['position'],
         'owners': entry['owners']}
        for entry in merged_projects.values()
    ]
    lines.extend(other_lines)
    lines.sort(key=lambda line: line['position'])

    missing = []
    items = []
    for line in lines:
        found = [receipts_by_key[key] for key in line['owners'] if key in receipts_by_key]
        if not found:
            missing.append({'member': line['member'], 'project': line['project']})
            continue

        if line['project'] == common_project:
            primary_receipts = [receipt for receipt in found if receipt.member == primary]
            if primary_receipts:
                # Both pre-merge registrations each hold an original receipt:
                # credit the primary registration's receipt and retain the rest.
                credited = primary_receipts[0]
                other_receipts = [receipt for receipt in found if receipt is not credited]
            else:
                # A single common receipt (from either old paper, or produced
                # after the merge with either paper) is adopted as credited.
                credited = found[0]
                other_receipts = found[1:]
        else:
            credited = found[0]
            other_receipts = []

        items.append({
            'member': line['member'],
            'project': line['project'],
            'credited': _receipt_dict(credited),
            'other_receipts': [_receipt_dict(receipt) for receipt in other_receipts],
        })

    document = {
        'visit': plan.visit,
        'number': number,
        'edition': plan.edition,
        'required': [[line['member'], line['project']] for line in lines],
        'items': items,
    }
    return document, missing
