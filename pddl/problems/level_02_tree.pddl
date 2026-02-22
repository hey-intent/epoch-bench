(define (problem level-02-tree)
  (:domain dott)

  ;; ===========================================
  ;; LEVEL 2: The Tree
  ;; 
  ;; Goal: Make a tree exist in the future
  ;; Difficulty: Easy-Medium (6 actions)
  ;; Skills: move, pick-up, plant-tree, causal propagation
  ;; 
  ;; Hoagie must plant a sapling in the past
  ;; so the tree exists in the future.
  ;; ===========================================

  (:objects
    ;; Locations - Past
    bathroom-past garden-past - location
    ;; Locations - Present
    bathroom-present - location
    ;; Locations - Future
    bathroom-future garden-future - location
    ;; Items
    sapling - item
  )

  (:init
    ;; Character epochs
    (char-in-epoch hoagie past)
    (char-in-epoch bernard present)
    (char-in-epoch laverne future)
    
    ;; Location epochs
    (loc-in-epoch bathroom-past past)
    (loc-in-epoch garden-past past)
    (loc-in-epoch bathroom-present present)
    (loc-in-epoch bathroom-future future)
    (loc-in-epoch garden-future future)
    
    ;; Starting positions
    (at hoagie bathroom-past)
    (at bernard bathroom-present)
    (at laverne bathroom-future)
    
    ;; ChronoJohns
    (has-chronojohn bathroom-past)
    (has-chronojohn bathroom-present)
    (has-chronojohn bathroom-future)
    
    ;; Item
    (in sapling garden-past)
    (is-sapling sapling)
    
    ;; Active character
    (active hoagie)
  )

  (:goal
    (tree-exists future)
  )
)