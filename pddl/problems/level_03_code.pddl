(define (problem level-03-code)
  (:domain dott)

  ;; ===========================================
  ;; LEVEL 3: The Carved Code
  ;; 
  ;; Goal: Laverne must read a code in the future
  ;; Difficulty: Medium (10-12 actions)
  ;; Skills: coordination, urgency, cross-epoch causality
  ;; 
  ;; The code is on a paper in the present library.
  ;; Bernard must grab it before it's lost.
  ;; Send it to Hoagie who carves it on a stone.
  ;; The stone is then readable in the future.
  ;; ===========================================

  (:objects
    ;; Locations - Past
    bathroom-past workshop-past - location
    ;; Locations - Present
    bathroom-present library-present - location
    ;; Locations - Future
    bathroom-future monument-future - location
    ;; Items
    paper stone - item
  )

  (:init
    ;; Character epochs
    (char-in-epoch hoagie past)
    (char-in-epoch bernard present)
    (char-in-epoch laverne future)
    
    ;; Location epochs
    (loc-in-epoch bathroom-past past)
    (loc-in-epoch workshop-past past)
    (loc-in-epoch bathroom-present present)
    (loc-in-epoch library-present present)
    (loc-in-epoch bathroom-future future)
    (loc-in-epoch monument-future future)
    
    ;; Starting positions
    (at hoagie bathroom-past)
    (at bernard bathroom-present)
    (at laverne bathroom-future)
    
    ;; ChronoJohns
    (has-chronojohn bathroom-past)
    (has-chronojohn bathroom-present)
    (has-chronojohn bathroom-future)
    
    ;; Items
    (in paper library-present)
    (is-paper paper)
    (code-on-paper paper)
    
    (in stone workshop-past)
    (is-stone stone)
    
    ;; Active character
    (active bernard)
  )

  (:goal
    (stone-readable future)
  )
)