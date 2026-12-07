def summarize_progress(plan, receipts, executable, moves, unavailable):
    rows = []
    for placement in plan.placements:
        member, project = placement.key
        row = {'member': member, 'project': project}
        receipt = receipts.get(placement.key)
        if receipt is not None:
            rows.append(dict(row, state='done', station=receipt.station, receipt=receipt.receipt))
            continue
        outcome = moves.get(placement.key)
        if outcome is not None and outcome.state == 'retained':
            rows.append(dict(row, state='done', station=outcome.station, receipt=outcome.receipt.receipt))
            continue
        if outcome is not None and outcome.state == 'pending':
            rows.append(dict(row, state='pending', station=None))
            continue
        station = outcome.station if outcome is not None else placement.station
        order = executable.get((station, member, project))
        if order is not None:
            rows.append(dict(row, state='ready', station=station, order=order))
        elif station in unavailable or outcome is not None:
            rows.append(dict(row, state='unknown', station=station))
        else:
            rows.append(dict(row, state='assigned', station=station))
    return rows
