import json
from rules import review_request

def load_requests(file_path):
    with open(file_path, "r", encoding="utf-8") as file:
        return json.load(file)


def main():
    requests = load_requests("data/sample_requests.json")

    for request in requests:
        result = review_request(request)
        print(json.dumps(result, indent=4))


if __name__ == "__main__":
    main()