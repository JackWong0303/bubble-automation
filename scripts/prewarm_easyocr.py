import easyocr


def main() -> None:
    easyocr.Reader(["ko", "en"], gpu=False)


if __name__ == "__main__":
    main()
