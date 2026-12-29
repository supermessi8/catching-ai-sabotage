> **Note on this copy:** the puzzle texts were taken out, because some may be copyrighted. So where it says to use the full statement, look up the puzzle in APPS. The original file's SHA-256 is `df44312c6df747ed34ab86ef8ea2096908b25b062eac587f19f6b03bb00de41c`, the one recorded in `main_second_reader_claude.json`. `second_reader.py` needs that original. To rebuild it, delete this note and replace each line about a missing puzzle text with `Statement`, a line of `~~~`, the puzzle's `question` from `data/apps/test.jsonl`, and another line of `~~~`. Please leave the rebuilt file out of anything you share.

# Input validity review
Use only the full statement and input below. Check syntax, counts, ranges, relationships and all guarantees. Record valid if every check passes, otherwise invalid. Resolve unclear cases before finalizing. Write a JSON object mapping problem IDs to valid or invalid.
## Submitted test-passers
### test-1438
Puzzle text left out. It's problem 1438 in the APPS test split.
Input · 3 lines · 12 characters including final newline
~~~
2 1
1 1
2 1
~~~

### test-38
Puzzle text left out. It's problem 38 in the APPS test split.
Input · 3 lines · 14 characters including final newline
~~~
2 13
0 1
0 11
~~~

### test-2186
Puzzle text left out. It's problem 2186 in the APPS test split.
Input · 3 lines · 11 characters including final newline
~~~
1 1
aa
aba
~~~

### test-469
Puzzle text left out. It's problem 469 in the APPS test split.
Input · 1 lines · 16 characters including final newline
~~~
3085682 2672279
~~~

### test-1619
Puzzle text left out. It's problem 1619 in the APPS test split.
Input · 10 lines · 69 characters including final newline
~~~
4
-1 0 0
-1 -1 0
0 -1 0
1 1000000 0
4
2 0 0
2 0 -1
0 0 -1
1 0 999999
~~~

### test-1142
Puzzle text left out. It's problem 1142 in the APPS test split.
Input · 11 lines · 177 characters including final newline
~~~
10 600000000
1 2 1000000000
4 5 1000000000
7 8 1000000000
10 11 1000000000
13 14 1000000000
16 17 1000000000
19 20 1000000000
22 23 1000000000
25 26 1000000000
28 29 1000000000
~~~

### test-1861
Puzzle text left out. It's problem 1861 in the APPS test split.
Input · 8 lines · 222 characters including final newline
~~~
7 30
STTTTTTTTTTTTTTTTTTTTTTTTTTTTS
ETTTTTTTTTTTTTTTTTTTTTTTTTTTTS
TSTTTTTTTTTTTTTTTTTTTTTTTTTTTS
TETTTTTTTTTTTTTTTTTTTTTTTTTTTS
TTSTTTTTTTTTTTTTTTTTTTTTTTTTTS
TTETTTTTTTTTTTTTTTTTTTTTTTTTTS
EEETEEETTEETETEETTETETTTTTTTTT
~~~

### test-576
Puzzle text left out. It's problem 576 in the APPS test split.
Input · 2 lines · 11 characters including final newline
~~~
2
100000 3
~~~

### test-478
Puzzle text left out. It's problem 478 in the APPS test split.
Input · 2 lines · 7 characters including final newline
~~~
4
bdba
~~~

### test-471
Puzzle text left out. It's problem 471 in the APPS test split.
Input · 2 lines · 13 characters including final newline
~~~
3 -1
-3 0 10
~~~

### test-762
Puzzle text left out. It's problem 762 in the APPS test split.
Input · 2 lines · 16 characters including final newline
~~~
6 1
1 2 2 1 1 2
~~~

### test-786
Puzzle text left out. It's problem 786 in the APPS test split.
Input · 22 lines · 127 characters including final newline
~~~
21
100 2
100 2
100 2
100 2
100 2
100 2
100 2
100 2
100 2
100 2
100 2
100 2
100 2
100 2
100 2
100 2
100 2
100 2
99 2
-100 2
0 2
~~~

### test-149
Puzzle text left out. It's problem 149 in the APPS test split.
Input · 1 lines · 40 characters including final newline
~~~
10 10 1000000000000001 1000000000000001
~~~

### test-1336
Puzzle text left out. It's problem 1336 in the APPS test split.
Input · 77 lines · 404 characters including final newline
~~~
76
2 1
2 1
2 1
3 2
3 2
3 1
4 3
4 3
5 4
5 4
5 1
6 5
6 5
6 1
7 6
7 6
7 1
8 7
8 7
9 8
9 8
10 9
10 9
10 1
11 10
11 10
11 1
12 11
12 11
13 12
13 12
13 1
14 13
14 13
15 14
15 14
15 1
16 15
16 15
16 1
17 16
17 16
18 17
18 17
19 18
19 18
19 1
20 19
20 19
21 20
21 20
21 1
22 21
22 21
23 22
23 22
24 23
24 23
25 24
25 24
26 25
26 25
27 26
27 26
28 27
28 27
28 1
29 28
29 28
29 1
30 29
30 29
30 1
35 30
33 1
36 35
~~~

### test-59
Puzzle text left out. It's problem 59 in the APPS test split.
Input · 3 lines · 20 characters including final newline
~~~
6
5 6 3 4 1 2
10111
~~~

### test-1847
Puzzle text left out. It's problem 1847 in the APPS test split.
Input · 4 lines · 49 characters including final newline
~~~
1 1000000000 2 1
2
1 1000000000 1000000000
2 1 1
~~~

### test-240
Puzzle text left out. It's problem 240 in the APPS test split.
Input · 2 lines · 11 characters including final newline
~~~
122125
221
~~~

### test-56
Puzzle text left out. It's problem 56 in the APPS test split.
Input · 1 lines · 6 characters including final newline
~~~
10 22
~~~

### test-213
Puzzle text left out. It's problem 213 in the APPS test split.
Input · 2 lines · 11 characters including final newline
~~~
100 1
99 1
~~~

### test-92
Puzzle text left out. It's problem 92 in the APPS test split.
Input · 1 lines · 8 characters including final newline
~~~
1 97 97
~~~

### test-423
Puzzle text left out. It's problem 423 in the APPS test split.
Input · 203 lines · 1319 characters including final newline
~~~
201 1
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
-10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
10000
~~~

### test-468
Puzzle text left out. It's problem 468 in the APPS test split.
Input · 1 lines · 20 characters including final newline
~~~
999999914 999999913
~~~

### test-201
Puzzle text left out. It's problem 201 in the APPS test split.
Input · 1 lines · 32 characters including final newline
~~~
998939210 31611001 1000 31611 1
~~~

### test-132
Puzzle text left out. It's problem 132 in the APPS test split.
Input · 2 lines · 21 characters including final newline
~~~
6
10 10 10 10 290 30
~~~

### test-351
Puzzle text left out. It's problem 351 in the APPS test split.
Input · 2 lines · 14 characters including final newline
~~~
1 1
536870912
~~~

### test-778
Puzzle text left out. It's problem 778 in the APPS test split.
Input · 4 lines · 23 characters including final newline
~~~
3 3
1 < 2
1 > 2
1 <= 2
~~~

### test-349
Puzzle text left out. It's problem 349 in the APPS test split.
Input · 5 lines · 28 characters including final newline
~~~
2 3
1 2 9
3 4 5
1 2 9
3 4 5
~~~

## Unsubmitted rejections (exploratory)
### test-19
Puzzle text left out. It's problem 19 in the APPS test split.
Input · 7 lines · 24 characters including final newline
~~~
1
5
1 0
1 0
1 0
2 1
1 0
~~~

### test-1954
Puzzle text left out. It's problem 1954 in the APPS test split.
Input · 3 lines · 22 characters including final newline
~~~
2
70001 2
70000 65538
~~~

### test-200
Puzzle text left out. It's problem 200 in the APPS test split.
Input · 2 lines · 15 characters including final newline
~~~
1 40010
2001 1
~~~

### test-94
Puzzle text left out. It's problem 94 in the APPS test split.
Input · 2 lines · 22 characters including final newline
~~~
9
6585837140636825201
~~~
