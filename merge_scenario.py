"""HTTP scenarios for the original and merged registration flows."""
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from station.gateway import ApiError, StationReplyUnknown
from tests.support import HttpCase

VISIT = "T01"
PRIMARY = "甲"
DUPLICATE = "甲-重登"
PAPER_STATIONS = {PRIMARY: "east", DUPLICATE: "west"}
PLACEMENTS = [
    {"member": DUPLICATE, "project": "touch", "station": "west"},
    {"member": DUPLICATE, "project": "oral", "station": "east"},
    {"member": PRIMARY, "project": "touch", "station": "east"},
]


class MergeCase(HttpCase):
    def setUp(self):
        super().setUp()
        assignment = {"visit": VISIT, "edition": "R1", "placements": PLACEMENTS}
        originals = self.lab.visit("/assign", assignment)["orders"]
        self.papers = {row["station"]: row["order"] for row in originals}
        for station, order in self.papers.items():
            self.lab.visit("/load", dict(visit=VISIT, order=order, station=station))
        self.merge = dict(visit=VISIT, number="M01", primary=PRIMARY, duplicate=DUPLICATE, keeper="east")
        self.close_visit = dict(visit=VISIT, number="C01")

    def coordinator(self, path, status, body):
        request = Request(self.lab._base("coordinator") + path,
                          data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                          headers={"Content-Type": "application/json"}, method="POST")
        try:
            response = urlopen(request, timeout=15)
        except HTTPError as error:
            response = error
        with response:
            document = json.load(response)
            self.assertEqual(response.code, status, document)
            return document

    def touch(self, member, number, station=None):
        paper_station = PAPER_STATIONS[member]
        return self.lab.delivery(station or paper_station, VISIT, self.papers[paper_station],
                                 member, "touch", number)

    def oral(self):
        return self.lab.delivery("east", VISIT, self.papers["east"], DUPLICATE, "oral", "O01")

    def move_touch(self, member):
        source = PAPER_STATIONS[member]
        destination = "east" if source == "west" else "west"
        return dict(visit=VISIT, number="H01", origin_order=self.papers[source],
                    destination=destination, targets=[[member, "touch"]])

    def refused_touch(self, member, number, station=None):
        with self.assertRaises(ApiError) as caught:
            self.touch(member, number, station)
        self.assertEqual(caught.exception.status, 409)

    def merge_success(self):
        document = self.coordinator("/merge_members", 200, self.merge)
        for field, value in dict(self.merge, state="merged").items():
            self.assertEqual(document[field], value, document)
        return document

    def fixed_record(self, touch, oral, other_receipts=None):
        issued = self.coordinator("/close_visit", 200, self.close_visit)
        self.assertEqual(issued["state"], "issued")
        record = issued["record"]
        self.assertEqual(record["required"], [[PRIMARY, "touch"], [PRIMARY, "oral"]])
        self.assertEqual(record["items"], [
            dict(member=PRIMARY, project="touch", credited=touch, other_receipts=other_receipts or []),
            dict(member=PRIMARY, project="oral", credited=oral, other_receipts=[]),
        ])
        return record


class V1(MergeCase):
    def test_original_flow(self):
        west = self.touch(DUPLICATE, "X01")
        retained = self.lab.visit("/move", self.move_touch(DUPLICATE))["outcomes"][0]
        self.assertEqual(retained["state"], "retained")
        self.assertEqual(retained["receipt"], west)
        incomplete = self.lab.visit("/close_visit", self.close_visit)
        self.assertEqual(incomplete["missing"], [
            dict(member=DUPLICATE, project="oral"), dict(member=PRIMARY, project="touch"),
        ])
        oral = self.oral()
        east = self.touch(PRIMARY, "E01")
        issued = self.lab.visit("/close_visit", self.close_visit)["record"]
        self.assertEqual(issued["items"], [west, oral, east])
        self.lab.reopen()
        self.assertEqual(self.lab.visit("/read_visit", {"number": "C01"}), issued)


class Merge(MergeCase):
    def test_committed_west_delivery_with_lost_reply(self):
        self.lab.cut("west", "/deliver", number="X01")
        with self.assertRaises(StationReplyUnknown):
            self.touch(DUPLICATE, "X01")
        west, = self.lab.station("west", "/receipts", {"visit": VISIT})
        result = self.merge_success()
        self.refused_touch(PRIMARY, "E01")
        self.refused_touch(DUPLICATE, "W01")
        self.refused_touch(DUPLICATE, "E02", "east")
        self.assertEqual(self.touch(DUPLICATE, "X01"), west)
        incomplete = self.coordinator("/close_visit", 200, self.close_visit)
        self.assertEqual(incomplete["state"], "incomplete")
        self.assertEqual(incomplete["missing"], [dict(member=PRIMARY, project="oral")])
        record = self.fixed_record(west, self.oral())
        self.lab.reopen()
        self.assertEqual(self.touch(DUPLICATE, "X01"), west)
        self.assertEqual(self.merge_success(), result)
        self.assertEqual(self.lab.visit("/read_visit", {"number": "C01"}), record)

    def test_both_original_receipts_are_kept(self):
        west = self.touch(DUPLICATE, "X01")
        east = self.touch(PRIMARY, "E01")
        self.merge["keeper"] = "west"
        self.merge_success()
        self.fixed_record(east, self.oral(), [west])

    def test_waiting_for_station_and_resubmitting(self):
        self.lab.stop("west")
        pending = self.coordinator("/merge_members", 202, self.merge)
        self.assertEqual(pending, {"state": "pending"})
        self.coordinator("/merge_members", 409, dict(self.merge, number="M02"))
        self.coordinator("/merge_members", 409, dict(self.merge, keeper="west"))
        self.coordinator("/move", 409, self.move_touch(PRIMARY))
        closing = self.coordinator("/close_visit", 202, self.close_visit)
        self.assertNotIn("record", closing)
        oral = self.oral()
        self.lab.reopen()
        self.merge_success()
        self.refused_touch(DUPLICATE, "W01")
        west_paper = self.touch(DUPLICATE, "E02", "east")
        self.assertEqual((west_paper["station"], west_paper["order"], west_paper["member"]),
                         ("east", self.papers["west"], DUPLICATE))
        self.fixed_record(west_paper, oral)

    def test_primary_paper_works_at_the_other_station(self):
        self.merge["keeper"] = "west"
        self.merge_success()
        self.lab.stop("coordinator")
        receipt = self.touch(PRIMARY, "W01", "west")
        self.assertEqual((receipt["station"], receipt["order"], receipt["member"]),
                         ("west", self.papers["east"], PRIMARY))
        self.refused_touch(DUPLICATE, "W02")

    def test_two_papers_compete_without_the_coordinator(self):
        self.merge_success()
        self.lab.stop("coordinator")
        ready = Barrier(2, timeout=10)

        def attempt(member, number):
            ready.wait()
            try:
                return self.touch(member, number, "east")
            except ApiError as error:
                self.assertEqual(error.status, 409)
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(attempt, PRIMARY, "E01")
            second = pool.submit(attempt, DUPLICATE, "E02")
            receipts = [receipt for receipt in (first.result(), second.result()) if receipt is not None]
        self.assertEqual(len(receipts), 1, receipts)
        winner, = receipts
        self.assertEqual(winner["station"], "east")
        self.assertEqual(winner["order"], self.papers[PAPER_STATIONS[winner["member"]]])
        self.assertEqual(self.lab.station("east", "/receipts", {"visit": VISIT}), receipts)
        self.lab.reopen()
        self.assertEqual(self.touch(winner["member"], winner["number"], "east"), winner)
        other = DUPLICATE if winner["member"] == PRIMARY else PRIMARY
        self.refused_touch(other, winner["number"], "east")
        self.fixed_record(winner, self.oral())

    def test_existing_transfer_blocks_merge(self):
        moved = self.lab.visit("/move", self.move_touch(PRIMARY))
        self.assertEqual(moved["outcomes"][0]["state"], "received")
        self.coordinator("/merge_members", 409, self.merge)
