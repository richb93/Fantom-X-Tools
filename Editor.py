from skin_editor import main

if __name__ == '__main__':
    import sys
    if '--self-test' in sys.argv:
        from test_suite import check, check_fax
        check()
        check_fax()
        sys.exit(0)
    main()
