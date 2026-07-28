from app.services.scoring import ReviewFacts, ScoringWeights, potential_points, score_review

W = ScoringWeights()
H = 3600


def facts(**kw):
    base = dict(
        sla_hours=24,
        elapsed_seconds=6 * H,
        breached=False,
        slot=1,
        lines_changed=200,
        files_changed=6,
        comments_left=4,
        change_requests=1,
    )
    base.update(kw)
    return ReviewFacts(**base)


class TestAntiFarming:
    def test_thorough_large_review_beats_a_single_rubber_stamp(self):
        big = score_review(
            facts(
                lines_changed=900,
                files_changed=24,
                elapsed_seconds=20 * H,
                comments_left=12,
                change_requests=3,
            )
        )
        stamp = score_review(
            facts(
                lines_changed=12,
                files_changed=1,
                elapsed_seconds=1 * H,
                comments_left=0,
                change_requests=0,
            )
        )
        assert big.total > stamp.total * 2

    def test_large_pr_approved_without_comment_loses_half(self):
        engaged = score_review(facts(lines_changed=900, comments_left=6))
        silent = score_review(
            facts(lines_changed=900, comments_left=0, change_requests=0)
        )
        assert silent.total < engaged.total * 0.6
        assert any(line.key == "empty_approval" for line in silent.lines)

    def test_small_pr_without_comment_is_not_penalised(self):
        small = score_review(facts(lines_changed=12, comments_left=0, change_requests=0))
        assert not any(line.key == "empty_approval" for line in small.lines)


class TestFairness:
    def test_larger_pr_scores_higher_at_equal_speed(self):
        small = score_review(facts(lines_changed=30, files_changed=2))
        large = score_review(facts(lines_changed=800, files_changed=20))
        assert large.total > small.total

    def test_review_one_outweighs_review_two(self):
        first = score_review(facts(slot=1))
        second = score_review(facts(slot=2))
        assert first.total > second.total

    def test_finishing_late_still_pays_something(self):
        late = score_review(facts(elapsed_seconds=30 * H, breached=True))
        assert late.total > 0

    def test_breach_costs_less_than_being_on_time(self):
        on_time = score_review(facts())
        late = score_review(facts(elapsed_seconds=30 * H, breached=True))
        assert late.total < on_time.total

    def test_rescue_is_rewarded(self):
        plain = score_review(facts())
        rescue = score_review(facts(was_rescue=True))
        assert rescue.total - plain.total >= W.rescue_bonus - 1


class TestReceipt:
    def test_every_factor_is_itemised(self):
        receipt = score_review(facts())
        keys = {line.key for line in receipt.lines}
        assert {"speed", "on_time", "depth", "complexity", "slot"} <= keys

    def test_receipt_serialises(self):
        data = score_review(facts()).as_dict()
        assert data["total"] >= 0
        assert isinstance(data["lines"], list)
        assert all("label" in line and "detail" in line for line in data["lines"])


class TestPotential:
    def test_chip_value_exceeds_any_realistic_award(self):
        chip = potential_points(24, 1, 200, 6)
        actual = score_review(facts()).total
        assert chip >= actual