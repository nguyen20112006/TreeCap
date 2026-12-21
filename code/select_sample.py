"""Draw the locked sample of 112 regions (seed 20261221) from the region table.

Reads only the sheet 'Bo' (regions) of the workbook, never the results.
Two regions are drawn from each quartile of net count in each of the 14
groups (design, width, height). Column names are Vietnamese:
'Ma bo' region id, 'Mach' design, 'Rong' width, 'Cao' height,
'So net phai noi' nets to connect, 'Nhom so net (1-4)' net-count quartile.

Usage: python select_sample.py region_table.xlsx locked_sample_112.csv
"""
import csv
import random
from collections import defaultdict
from pathlib import Path
import argparse
import openpyxl

def select(input_path, output_path):
    book = openpyxl.load_workbook(input_path, read_only=True, data_only=True)
    try:
        rows = list(book['Bo'].values)
    finally:
        book.close()
    cols, boards = rows[0], rows[1:]
    col = {name: i for i, name in enumerate(cols)}
    assert len(boards) == 1362
    assert len({row[col['Ma bo']] for row in boards}) == len(boards)
    groups = defaultdict(list)
    for row in boards:
        groups[tuple(row[col[key]] for key in ('Mach','Rong','Cao'))].append(row)
    assert len(groups) == 14
    rng = random.Random(20261221)
    chosen = []
    for key, arr in sorted(groups.items()):
        arr.sort(key=lambda r: (r[col['So net phai noi']],r[col['Ma bo']]))
        for q in range(4):
            quartile = arr[len(arr)*q//4:len(arr)*(q+1)//4]
            assert len(quartile) >= 2, (key,q)
            for row in sorted(rng.sample(quartile,2),key=lambda r:r[col['Ma bo']]):
                chosen.append((*row,q+1))
    assert len(chosen)==112
    with Path(output_path).open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f)
        writer.writerow([*cols,'Nhom so net (1-4)'])
        writer.writerows(chosen)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('xlsx')
    parser.add_argument('csv')
    args=parser.parse_args()
    select(args.xlsx,args.csv)
