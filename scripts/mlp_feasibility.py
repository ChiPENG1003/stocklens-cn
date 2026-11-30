"""Feasibility check: can a small MLP improve the fuzzy-intent classifier?

Not part of the product. Development-only dependencies: numpy, scikit-learn.
    python3 -m pip install numpy scikit-learn
    python3 scripts/mlp_feasibility.py

Compares the shipped char-tfidf-v1 model with a one-hidden-layer MLP (32 units)
trained on the same 155 phrases and the same character n-gram TF-IDF features.
Abstention thresholds are chosen by 5-fold cross-validation on the training
corpus only, never on the test phrases. Results are reported over 10 seeds.
"""
import sys, statistics, unicodedata, warnings
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
warnings.filterwarnings("ignore")
import numpy as np
from sklearn.neural_network import MLPClassifier
from sklearn.model_selection import StratifiedKFold
from stocklens import intent_model as im

# ---- data: the project's own corpus and its own held-out tests ----
X_text = [p for tag, ps in im.CORPUS.items() for p in ps]
y = [tag for tag, ps in im.CORPUS.items() for p in ps]
HELD = {
 "growth": ["这家企业的主营业务增长不错","利润增长情况比之前好","公司收入和净利润都增长了一点","企业最近赚钱能力回升了"],
 "value": ["估值便宜些比较合适","想找估值合理一些的票","相比公司的盈利价格不高","股票定价比市场低一点"],
 "stable": ["股价的波动率要低一点","这只股走势稳稳当当","少点大起大落的行情","走势最近比较平缓"],
 "momentum": ["近一个月股价涨得比别的多","股价过去一月一直走高","近期价格有上行动量","过去几周价格稳步上涨"],
 "roe": ["希望自有资本的回报率高","股东的钱赚得更多","净资产的获利能力好些","公司的净资产收益率比较高"],
 "size": ["总市值靠前的大公司","市值规模明显较大","更偏向市值大的股票","企业规模要大一截"],
}
BOUNDARY = ["问分析师人数","我爱成熟公司的老板","资产负债率要低","明年一定涨十倍","近五日成交额突然放大",
 "看资产负债表上的总资产收益率","希望股价剧烈波动","公司经营规模有多小","喜欢小盘股票","股价近期涨得多同时估值便宜",
 "股价忽上忽下的刺激","股价最近走得稳一点 也偏好大盘股"]
# extra everyday paraphrases (written by Claude for this check; clear labels only)
EXTRA = {"growth":["业绩向好","业绩改善","经营好转","基本面改善"],"value":["估值不贵","便宜","不贵","估值偏低"],
 "stable":["走势稳","股价波动小","低波动","走势平稳"],"momentum":["最近表现强势"],"size":["大盘股","市值大"],"roe":["ROE高"]}

def pre_reject(text):
    """Same rule-based guards the current model applies before scoring."""
    c = unicodedata.normalize("NFKC", text).strip().rstrip("。！？!?")
    if not c.strip() or len(text) > 80: return True
    if im._MULTI_CLAUSE.search(c): return True
    if im._ROA.search(c) or (im._HIGH_VOLATILITY.search(c) and not im._NEGATION.search(c)): return True
    return False

def featurize(texts, vocab, freq, n):
    M = np.zeros((len(texts), len(vocab)))
    for i,t in enumerate(texts):
        v = im._vectorize(im._features(unicodedata.normalize("NFKC", t).strip().rstrip("。！？!?")), freq, n)
        for g,w in v.items():
            j = vocab.get(g)
            if j is not None: M[i,j] = w
    return M

def fit_vocab(texts):
    from collections import Counter
    docs = [im._features(t) for t in texts]
    freq = Counter(g for d in docs for g in d)
    vocab = {g:i for i,g in enumerate(sorted(freq))}
    return vocab, freq, len(docs)

def mlp(seed): return MLPClassifier(hidden_layer_sizes=(32,), alpha=1e-3, max_iter=2000, random_state=seed)

def decide(probs, classes, t_p, t_m):
    order = np.argsort(probs)[::-1]
    top, second = probs[order[0]], probs[order[1]]
    tag = classes[order[0]]
    if tag == "abstain" or top < t_p or top - second < t_m: return None
    return tag

def tune(seed):
    """Choose abstention thresholds by 5-fold CV on the TRAINING corpus only."""
    yarr = np.array(y); grid = [(p,m) for p in (0.3,0.4,0.5,0.6,0.7) for m in (0.0,0.1,0.2,0.3)]
    score = {g:0.0 for g in grid}
    for tr, te in StratifiedKFold(5, shuffle=True, random_state=seed).split(X_text, y):
        tr_t=[X_text[i] for i in tr]; vocab,freq,n = fit_vocab(tr_t)
        clf = mlp(seed).fit(featurize(tr_t,vocab,freq,n), yarr[tr])
        P = clf.predict_proba(featurize([X_text[i] for i in te],vocab,freq,n))
        for g in grid:
            for k,i in enumerate(te):
                pred = None if pre_reject(X_text[i]) else decide(P[k], clf.classes_, *g)
                truth = None if y[i]=="abstain" else y[i]
                # reward correct, punish wrong label heavily, abstain = 0
                score[g] += 1 if pred==truth else (-3 if pred is not None else 0)
    return max(grid, key=score.get)

def evaluate(predict):
    held = [predict(p)==lab for lab,ps in HELD.items() for p in ps]
    held_none = [predict(p) is None for lab,ps in HELD.items() for p in ps]
    wrong = 24 - sum(held) - sum(held_none)
    bnd = sum(predict(p) is None for p in BOUNDARY)
    ex = [(predict(p),lab) for lab,ps in EXTRA.items() for p in ps]
    return sum(held), sum(held_none), wrong, bnd, sum(a==b for a,b in ex), sum(a is None for a,_ in ex), sum(a is not None and a!=b for a,b in ex), len(ex)

base = evaluate(lambda t: im.classify_fuzzy_intent(t)["tag"])
print("current char-tfidf-v1: held correct/abstain/wrong = %d/%d/%d | boundary abstain %d/12 | extra correct/abstain/wrong = %d/%d/%d of %d" % base)

vocab,freq,n = fit_vocab(X_text); Xall = featurize(X_text,vocab,freq,n)
rows=[]
for seed in range(10):
    tp,tm = tune(seed)
    clf = mlp(seed).fit(Xall, y)
    def predict(t, clf=clf, tp=tp, tm=tm):
        if pre_reject(t): return None
        return decide(clf.predict_proba(featurize([t],vocab,freq,n))[0], clf.classes_, tp, tm)
    r = evaluate(predict); rows.append(r)
    print("MLP seed %d (thr p=%.1f m=%.1f): held %d/%d/%d | boundary %d/12 | extra %d/%d/%d of %d" % ((seed,tp,tm)+r))
cols = list(zip(*rows))
names = ["held correct","held abstain","held wrong","boundary abstain","extra correct","extra abstain","extra wrong"]
for name,c in zip(names, cols): print(f"  {name:16} min {min(c)}  median {statistics.median(c)}  max {max(c)}")
print("vocab size", len(vocab), "params", len(vocab)*32+32+32*7+7)

print("\n--- boundary phrases MLP did NOT abstain on ---")
from collections import Counter
leaks = Counter()
for seed in range(10):
    tp,tm = tune(seed); clf = mlp(seed).fit(Xall, y)
    for p in BOUNDARY:
        if pre_reject(p): continue
        tag = decide(clf.predict_proba(featurize([p],vocab,freq,n))[0], clf.classes_, tp, tm)
        if tag: leaks[(p,tag)] += 1
for (p,tag),k in leaks.most_common(): print(f"  {p} -> {tag}  ({k}/10 seeds)")
