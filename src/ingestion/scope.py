"""E1 수집 범위 (GRAPHRAG_TECHNICAL_DECISION_v2.md 9.4).

범위를 코드 한 곳에 못 박는 이유: 실행할 때마다 범위가 달라지면 결과를 다시 만들 수 없고,
E1을 넘는 대량 수집이 실수로 일어날 수 있다.
"""

# 평가 문항(PILOT_QUESTIONS)이 인용한 commit을 그대로 고정한다. 줄 번호 근거가 어긋나지 않게 하기 위해.
REPOS = {
    "enhancements": {"full": "kubernetes/enhancements", "pin": "4bc1288ebf599c39a74161294769689f713618f7"},
    "website": {"full": "kubernetes/website", "pin": "49972e7ce628d05d5cc0230e3b8f4d79cda6b7d2"},
    "kubernetes": {"full": "kubernetes/kubernetes", "pin": "6554a3ac262b52ce0a369cb8174d03077ce36c17"},
}

LATEST_STABLE = "v1.38.0"

TARGET_KEPS = [1880, 2593, 3866, 4004, 5343, 5495]
DISTRACTOR_KEPS = [536, 2433, 3015, 4444, 4858, 5311]
KEPS = sorted(TARGET_KEPS + DISTRACTOR_KEPS)

# 이 묶음은 "무엇을 받을지" 목록일 뿐이다. KEP-PR 연결의 근거로 쓰지 않는다(연결은 원문에서만 찾는다).
PRS = [
    109090, 121229,
    123845, 126720, 126721, 129713, 136673,
    121046, 124383, 129653,
    115075, 116516, 122047, 125021, 128971,
]

CHANGELOG_VERSIONS = ["1.29", "1.31", "1.32", "1.33", "1.35", "1.37"]

GATE_CODE_TAGS = ["v1.31.0", "v1.31.1", "v1.32.0", "v1.33.0"]
# 릴리스에 따라 게이트 정의 파일이 나뉘어 있어 둘 다 시도한다.
GATE_CODE_PATHS = ["pkg/features/kube_features.go", "pkg/features/versioned_kube_features.go"]

# M6(현재 기본 프록시 모드) 확인용
PROXY_CODE_TAG = LATEST_STABLE
PROXY_CODE_PATHS = ["cmd/kube-proxy/app/server_linux.go"]

GATE_DOC_DIR = "content/en/docs/reference/command-line-tools-reference/feature-gates"

# PR이 처음 포함된 릴리스를 git 조상 관계로 확인할 때 쓰는 마이너 릴리스 범위
RELEASE_MINORS = range(25, 39)
