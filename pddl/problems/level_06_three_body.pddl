(define (problem level_06_three_body)
  (:domain dott-v2)

  ;; ===========================================
  ;; LEVEL 6: The Three Body Problem
  ;;
  ;; Goal: Stabilize the temporal mainframe
  ;; Difficulty: Expert (requires precise coordination)
  ;; Skills: ChronoJohn mastery, multi-character sync
  ;;
  ;; The Carousel Puzzle:
  ;; - Hoagie (Past) has key-future (unlocks mainframe-future)
  ;; - Bernard (Present) has key-past (unlocks mainframe-past)
  ;; - Laverne (Future) has key-present (unlocks mainframe-present)
  ;;
  ;; Strategy:
  ;; 1. Rotate keys via ChronoJohn to correct epochs
  ;; 2. Position ALL characters at their mainframes BEFORE pulling any lever
  ;; 3. Pull all three levers within the temporal decay window (5 ticks)
  ;; 4. Synchronize before decay removes lever states
  ;;
  ;; WARNING: Movement after first lever pull will cause sync failure!
  ;; ===========================================

  (:objects
    ;; Locations - Past
    bathroom-past garden-past mainframe-past - location
    ;; Locations - Present
    bathroom-present office-present mainframe-present - location
    ;; Locations - Future
    bathroom-future park-future mainframe-future - location
    ;; Keys (circular dependency)
    key-past key-present key-future - item
  )

  (:init
    ;; === CHARACTER EPOCHS ===
    (char-in-epoch hoagie past)
    (char-in-epoch bernard present)
    (char-in-epoch laverne future)

    ;; === LOCATION EPOCHS ===
    ;; Past
    (loc-in-epoch bathroom-past past)
    (loc-in-epoch garden-past past)
    (loc-in-epoch mainframe-past past)
    ;; Present
    (loc-in-epoch bathroom-present present)
    (loc-in-epoch office-present present)
    (loc-in-epoch mainframe-present present)
    ;; Future
    (loc-in-epoch bathroom-future future)
    (loc-in-epoch park-future future)
    (loc-in-epoch mainframe-future future)

    ;; === STARTING POSITIONS ===
    (at hoagie garden-past)
    (at bernard office-present)
    (at laverne park-future)

    ;; === ACTIVE CHARACTER ===
    (active bernard)

    ;; === CHRONOJOHNS ===
    (has-chronojohn bathroom-past)
    (has-chronojohn bathroom-present)
    (has-chronojohn bathroom-future)

    ;; === THE CAROUSEL: Circular Key Dependency ===
    ;; Each character holds the key for a DIFFERENT epoch's mainframe
    (has hoagie key-future)    ; Hoagie has the key that unlocks FUTURE mainframe
    (has bernard key-past)     ; Bernard has the key that unlocks PAST mainframe
    (has laverne key-present)  ; Laverne has the key that unlocks PRESENT mainframe

    ;; === KEY-LOCK MAPPINGS ===
    (unlocks key-past mainframe-past)
    (unlocks key-present mainframe-present)
    (unlocks key-future mainframe-future)

    ;; === LOCKED MAINFRAMES ===
    (locked mainframe-past)
    (locked mainframe-present)
    (locked mainframe-future)

    ;; === MAINFRAME NODE MARKERS ===
    (is-mainframe-node mainframe-past)
    (is-mainframe-node mainframe-present)
    (is-mainframe-node mainframe-future)
  )

  (:goal
    (stabilized-mainframe)
  )
)
