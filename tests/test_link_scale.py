import random
import time
import unittest

import link_proposals as lp

TAG_BONUS = lp.TAG_BONUS


def brute_force_score_pairs(notes, min_score, top_k):
    """Reference: the original all-pairs scan. The indexed score_pairs must reproduce it exactly."""
    ids = sorted(notes)
    pairs = {}
    for a in ids:
        ranked = []
        for b in ids:
            if b == a:
                continue
            shared = notes[a]['tags'] & notes[b]['tags']
            union = notes[a]['tags'] | notes[b]['tags']
            jaccard = len(shared) / len(union) if union else 0.0
            score = round(min(1.0, lp.cosine(notes[a]['vec'], notes[b]['vec']) + TAG_BONUS * jaccard), 4)
            if score > 0 and score >= min_score:
                ranked.append((-score, b, sorted(shared)))
        ranked.sort(key=lambda item: (item[0], item[1]))
        for neg_score, b, shared in ranked[:top_k]:
            pairs[tuple(sorted((a, b)))] = (-neg_score, shared)
    return pairs


def make_notes(count, seed, vocab=400, tag_pool=60):
    """Synthetic link notes with a skewed vocabulary, so terms and tags are shared unevenly."""
    rng = random.Random(seed)
    words = ['word{}'.format(i) for i in range(vocab)] + ['파스타{}'.format(i) for i in range(40)]
    weights = [1.0 / (i + 1) for i in range(len(words))]
    tags_all = ['tag{}'.format(i) for i in range(tag_pool)]
    docs, tag_sets = {}, {}
    for i in range(count):
        nid = 'n{:05d}'.format(i)
        tokens = lp.tokenize(' '.join(rng.choices(words, weights, k=rng.randint(3, 25))))
        docs[nid] = tokens
        tag_sets[nid] = {t for t in rng.choices(tags_all, k=rng.randint(0, 3))}
    vectors = lp.tfidf_vectors(docs)
    return {nid: {'tokens': docs[nid], 'tags': tag_sets[nid], 'vec': vectors[nid]} for nid in docs}


class TestIndexedScoringMatchesBruteForce(unittest.TestCase):
    def test_identical_pairs_across_seeds_thresholds_and_top_k(self):
        for seed in (1, 2, 3):
            notes = make_notes(120, seed)
            for min_score in (0.0, 0.2, 0.5):
                for top_k in (1, 3, 8):
                    with self.subTest(seed=seed, min_score=min_score, top_k=top_k):
                        self.assertEqual(lp.score_pairs(notes, min_score, top_k),
                                         brute_force_score_pairs(notes, min_score, top_k))

    def test_tag_only_overlap_is_still_found(self):
        notes = {
            'a': {'tokens': ['x'], 'tags': {'python'}, 'vec': {'x': 1.0}},
            'b': {'tokens': ['y'], 'tags': {'python'}, 'vec': {'y': 1.0}},
            'c': {'tokens': ['z'], 'tags': set(), 'vec': {'z': 1.0}},
        }
        pairs = lp.score_pairs(notes, 0.1, 3)
        self.assertEqual(set(pairs), {('a', 'b')})
        self.assertEqual(pairs[('a', 'b')], (0.2, ['python']))
        self.assertEqual(pairs, brute_force_score_pairs(notes, 0.1, 3))

    def test_no_shared_terms_or_tags_gives_no_pairs(self):
        notes = {'a': {'tokens': ['x'], 'tags': {'p'}, 'vec': {'x': 1.0}},
                 'b': {'tokens': ['y'], 'tags': {'q'}, 'vec': {'y': 1.0}}}
        self.assertEqual(lp.score_pairs(notes, 0.0, 3), {})


class TestScale(unittest.TestCase):
    def test_build_candidates_3000_notes_under_20_seconds(self):
        count = 3000
        rng = random.Random(7)
        words = ['word{}'.format(i) for i in range(20000)]
        weights = [1.0 / (i + 1) ** 0.3 for i in range(len(words))]
        records, links = {}, {}
        for i in range(count):
            nid = 'note{:04d}'.format(i)
            body = ' '.join(rng.choices(words, weights, k=60))
            records[nid] = {'id': nid, 'title': ' '.join(rng.choices(words, weights, k=4)),
                            'category': 'cat{}'.format(i % 12),
                            'tags': ['tag{}'.format(rng.randrange(400)), 'tag{}'.format(rng.randrange(400))],
                            'places': []}
            links[nid] = {'note': 'links/' + nid, 'body': body}
        start = time.perf_counter()
        candidates = lp.build_candidates(records, links, lp.DEFAULT_MIN_SCORE, lp.DEFAULT_TOP_K)
        elapsed = time.perf_counter() - start
        self.assertGreater(len(candidates), 0)
        self.assertLess(elapsed, 20.0, 'build_candidates took {:.2f}s for {} notes'.format(elapsed, count))


if __name__ == '__main__':
    unittest.main()
