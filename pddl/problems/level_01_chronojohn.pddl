(define (problem level-01-hello-chronojohn)
  (:domain dott)

  ;; ===========================================
  ;; LEVEL 1: Hello ChronoJohn
  ;; 
  ;; Goal: Send an object from past to future
  ;; Difficulty: Easy (5 actions)
  ;; Skills: move, pick-up, send-via-chronojohn
  ;; ===========================================

  (:objects
    ;; Locations
    bathroom-past garden-past - location
    bathroom-present - location
    bathroom-future - location
    ;; Items
    hammer - item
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
    
    ;; Starting positions
    (at hoagie bathroom-past)
    (at bernard bathroom-present)
    (at laverne bathroom-future)
    
    ;; ChronoJohn toilets (time-travel portals)
    (has-chronojohn bathroom-past)
    (has-chronojohn bathroom-present)
    (has-chronojohn bathroom-future)
    
    ;; Item location
    (in hammer garden-past)
    
    ;; Active character
    (active hoagie)
  )

  (:goal
    (has laverne hammer)
  )
)