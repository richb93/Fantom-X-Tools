from studio import main

if __name__ == '__main__':
    import sys
    if '--self-test' in sys.argv:
        from test_suite import check
        check()
        sys.exit(0)
    main('Librarian')
