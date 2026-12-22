import unittest

from trademark_dataset import parse as jp

V = " " * 44  # value column of the modern journal layout

HEAD = "\n".join([
    " आवेदन सं या/Application Number: 6276736" + " " * 40 + "जनल सं या/Journal Number: 2289",
    " आवेदन क ितिथ/Date of Filing:" + " " * 30 + "जनल काशन ितिथ/Journal Publication Date:",
    " 29-01-2024" + " " * 100 + "30/11/2026",
    "                       TRADE MARKS PUBLICATION DETAILS",
    "आवेदन का िववरण /Application Details:",
]) + "\n"
TAIL = "\n".join([
    " आवेदक का कार / Type of Applicant           Body Incorporate",
    " वग /Class                                  1",
    V + "Class 1: Fertilizers; Agricultural chemicals.",
    " व तु का िववरण / Description of",
    " Goods/Services",
    " तब से उपयोग कया जाता है/ Used Since        Proposed to be Used",
    "  े ािधकार / Jurisdiction                   MUMBAI",
    " शत और ितबंध / Condition And                N/A",
    " Restriction",
    " िव ािपत ापार िच ह /Advertised Trade Mark",
    V + "Swarna Lipi",
    "                                  41",
]) + "\n"


def page(middle: str) -> str:
    return HEAD + middle + TAIL


class AdvertisedTest(unittest.TestCase):
    def test_one_line_proprietor_and_address(self):
        mid = "\n".join([
            "  व वधारी/आवेदक / Proprietor/Applicant      ZUARI FARMHUB LIMITED",
            "  व वधारी/आवेदक का पता/                     Jai Kisaan Bhawan, Goa - 403726",
            " Proprietor/Applicant Address",
        ]) + "\n"
        ev = jp.parse_advertised(page(mid))
        self.assertEqual(ev["application_no"], 6276736)
        self.assertEqual(ev["journal_no"], 2289)
        self.assertEqual(ev["filing_date"], "2024-01-29")
        self.assertEqual(ev["journal_date"], "2026-11-30")
        self.assertEqual(ev["proprietor"], "ZUARI FARMHUB LIMITED")
        self.assertEqual(ev["address"], "Jai Kisaan Bhawan, Goa - 403726")
        self.assertEqual(ev["class"], 1)
        self.assertEqual(ev["goods"], "Class 1: Fertilizers; Agricultural chemicals.")
        self.assertEqual(ev["used_since"], "Proposed to be Used")
        self.assertEqual(ev["jurisdiction_office"], "MUMBAI")
        self.assertEqual(ev["condition"], "N/A")
        self.assertEqual(ev["mark_text"], "Swarna Lipi")

    def test_proprietor_label_between_two_value_lines(self):
        mid = "\n".join([
            V + "MERIL LIFE SCIENCES PRIVATE LIMITED TRADING AS MERIL",
            "  व वधारी/आवेदक / Proprietor/Applicant",
            V + "LIFE SCIENCES",
            "  व वधारी/आवेदक का पता/                     Survey No. 135, Vapi - 396191, Gujarat",
            " Proprietor/Applicant Address",
        ]) + "\n"
        ev = jp.parse_advertised(page(mid))
        self.assertEqual(ev["proprietor"], "MERIL LIFE SCIENCES PRIVATE LIMITED TRADING AS MERIL LIFE SCIENCES")
        self.assertEqual(ev["address"], "Survey No. 135, Vapi - 396191, Gujarat")

    def test_address_label_in_the_middle_of_three_lines(self):
        mid = "\n".join([
            "  व वधारी/आवेदक / Proprietor/Applicant      BIOWEAVE LIFESCIENCES PRIVATE LIMITED",
            V + "URANUS AVENUE, GROUND FLOOR",
            "  व वधारी/आवेदक का पता/",
            V + "VISAKHAPATNAM - 530031,",
            " Proprietor/Applicant Address",
            V + "ANDHRA PRADESH, INDIA;",
        ]) + "\n"
        ev = jp.parse_advertised(page(mid))
        self.assertEqual(ev["proprietor"], "BIOWEAVE LIFESCIENCES PRIVATE LIMITED")
        self.assertEqual(ev["address"], "URANUS AVENUE, GROUND FLOOR VISAKHAPATNAM - 530031, ANDHRA PRADESH, INDIA;")

    def test_block_that_runs_onto_the_next_page(self):
        mid = "\n".join([
            "  व वधारी/आवेदक / Proprietor/Applicant      A LTD",
            "  व वधारी/आवेदक का पता/                     Somewhere",
            " Proprietor/Applicant Address",
        ]) + "\n"
        first = HEAD + mid + "\n".join([
            " आवेदक का कार / Type of Applicant           Body Incorporate",
            " वग /Class                                  99 (Multi-Class)",
            V + "Class 3: soap;",
        ]) + "\n"
        second = "\n".join([
            V + "Class 5: medicine.",
            " व तु का िववरण / Description of",
            " तब से उपयोग कया जाता है/ Used Since        01/01/2000",
            "  े ािधकार / Jurisdiction                   DELHI",
            " शत और ितबंध / Condition And                N/A",
            " िव ािपत ापार िच ह /Advertised Trade Mark",
            V + "MULTI",
        ]) + "\n"
        res = jp.parse_issue([first, second])
        ev = res["events"][0]
        self.assertEqual(res["unparsed_pages"], [])
        self.assertEqual(ev["class"], 99)
        self.assertEqual(ev["goods"], "Class 3: soap; Class 5: medicine.")
        self.assertEqual(ev["used_since"], "01/01/2000")
        self.assertEqual(ev["pages"], 2)


class ListsTest(unittest.TestCase):
    def test_renewed_and_removed_rows(self):
        renewed = ["Renewed Trade Mark Applications", "APPL NO   CLASS   RENEWAL DATE",
                   "   8703     6      25-11-2026 00:00:00", "   9794    33      21-12-2026 00:00:00", "  6548"]
        removed = ["Removed Trade Marks", "   8730     9     25-11-2026 11:57:56", "  6694"]
        a = list(jp.parse_list_page(renewed, "renewed"))
        self.assertEqual(a[0], {"type": "renewed", "application_no": 8703, "class": 6, "date": "2026-11-25"})
        self.assertEqual(len(a), 2)
        b = list(jp.parse_list_page(removed, "removed"))
        self.assertEqual(b[0]["time"], "11:57:56")
        self.assertEqual(b[0]["date"], "2026-11-25")

    def test_registered_grid_ignores_the_page_number(self):
        lines = ["Registered Trademark Applications", "Following applications have been Registered",
                 "  5969552   5970939   5971275", "  5971747   5983355", "  6056"]
        got = [e["application_no"] for e in jp.parse_list_page(lines, "registered")]
        self.assertEqual(got, [5969552, 5970939, 5971275, 5971747, 5983355])

    def test_issue_header_and_sections(self):
        p0 = "Trade Marks Journal No: 2289\nDate: 30/11/2026\n"
        p1 = "Renewed Trade Mark Applications\n   8703    6    25-11-2026 00:00:00\n   99\n"
        p2 = "Removed Trade Marks\n   8730    9    25-11-2026 11:57:56\n   100\n"
        res = jp.parse_issue([p0, p1, p2])
        self.assertEqual((res["journal_no"], res["journal_date"]), (2289, "2026-11-30"))
        self.assertEqual([e["type"] for e in res["events"]], ["renewed", "removed"])
        self.assertTrue(all(e["journal_no"] == 2289 and e["journal_date"] == "2026-11-30" for e in res["events"]))


if __name__ == "__main__":
    unittest.main()
