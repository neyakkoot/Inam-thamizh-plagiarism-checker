from app import compare_against_corpus, normalize_text, tokenize


def test_tamil_unicode_normalization():
    assert normalize_text("தமிழ்   மொழி\nஆய்வு") == "தமிழ் மொழி ஆய்வு"


def test_tamil_tokenization():
    assert tokenize("தமிழ் மொழியின் சிறப்புகள் உலகறிந்தவை.") == [
        "தமிழ்", "மொழியின்", "சிறப்புகள்", "உலகறிந்தவை"
    ]


def test_four_word_phrase_is_detected():
    units = [{"page": 1, "text": "தமிழ் மொழியின் சிறப்புகள் உலகறிந்தவை இன்று"}]
    refs = [{"title": "மாதிரி மூலம்", "url": "https://example.org", "text": "தமிழ் மொழியின் சிறப்புகள் உலகறிந்தவை"}]
    result = compare_against_corpus(units, refs, n=4)
    assert result["match_count"] == 1
    assert result["matches"][0]["matched_phrase"] == "தமிழ் மொழியின் சிறப்புகள் உலகறிந்தவை"


def test_nonmatching_text():
    units = [{"page": 1, "text": "தமிழ் இலக்கியம் மிகப் பழமையானது"}]
    refs = [{"title": "மாற்று", "url": "", "text": "கணினி அறிவியல் புதிய துறை"}]
    result = compare_against_corpus(units, refs, n=4)
    assert result["match_count"] == 0
