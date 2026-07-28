import random

from app.services.assignment import Candidate, Context, SkipReason, select_reviewer

RNG = random.Random(7)


def pool(n=5, **overrides):
    return [
        Candidate(user_id=i, display_name=f"user{i}", **overrides)
        for i in range(1, n + 1)
    ]


def ctx(**kw):
    base = dict(
        author_id=None,
        previous_holder_ids=set(),
        breached_holder_ids=set(),
        hop_count=0,
        max_hops=2,
    )
    base.update(kw)
    return Context(**base)


class TestExclusions:
    def test_author_never_reviews_their_own_pr(self):
        for _ in range(50):
            decision = select_reviewer(pool(), ctx(author_id=3), RNG)
            assert decision.assignee_id != 3
        assert SkipReason.AUTHOR in select_reviewer(pool(), ctx(author_id=3), RNG).skipped.values()

    def test_previous_holders_are_skipped(self):
        decision = select_reviewer(pool(), ctx(previous_holder_ids={1, 2}), RNG)
        assert decision.assignee_id not in (1, 2)

    def test_prior_breachers_are_skipped(self):
        decision = select_reviewer(pool(), ctx(breached_holder_ids={4}), RNG)
        assert decision.assignee_id != 4

    def test_people_who_opted_out_are_skipped(self):
        candidates = pool()
        candidates[0].accepts_reviews = False
        decision = select_reviewer(candidates, ctx(), RNG)
        assert decision.assignee_id != 1


class TestLoadBalancing:
    def test_idle_reviewers_are_favoured(self):
        candidates = pool(3)
        candidates[0].open_reviews = 0
        candidates[1].open_reviews = 2
        candidates[2].open_reviews = 3
        counts = {1: 0, 2: 0, 3: 0}
        rng = random.Random(99)
        for _ in range(3000):
            counts[select_reviewer(candidates, ctx(), rng).assignee_id] += 1
        assert counts[1] > counts[2] > counts[3]

    def test_capacity_blocks_assignment(self):
        candidates = pool(3)
        candidates[0].open_reviews = 3
        candidates[0].max_concurrent = 3
        decision = select_reviewer(candidates, ctx(), RNG)
        assert decision.assignee_id != 1


class TestEscalation:
    def test_escalates_once_hops_are_exhausted(self):
        decision = select_reviewer(pool(), ctx(hop_count=2, max_hops=2), RNG)
        assert decision.escalate
        assert decision.assignee_id is None

    def test_escalates_when_nobody_is_eligible(self):
        decision = select_reviewer(
            pool(2), ctx(author_id=1, previous_holder_ids={2}), RNG
        )
        assert decision.escalate

    def test_capacity_alone_does_not_stall_a_review(self):
        candidates = pool(3, open_reviews=5, max_concurrent=3)
        decision = select_reviewer(candidates, ctx(), RNG)
        assert not decision.escalate
        assert decision.assignee_id is not None