"""Member 3 package: common comparator, scoring, Merge/Quick/Heap Sort, top-k."""
from championship.comparator import Comparator, compare_entries, ranking_key
from championship.scoring import (POINTS_TABLE, FASTEST_LAP_BONUS, ChampionshipEntry,
                                  RaceOutcome, RaceResult, Season, classify,
                                  compute_standings, from_round_rows, points_for)
from championship.sorting import (heap_sort, heap_sort_steps, merge_sort,
                                  merge_sort_steps, quick_sort, quick_sort_steps, rank,
                                  SORTS, SORT_STEPS)
from championship.topk import top_k, top_k_heapify, top_k_steps
