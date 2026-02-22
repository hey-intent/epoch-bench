(define (problem level-04-prison)
  (:domain dott)

  ;; ===========================================
  ;; LEVEL 4: The Vault
  ;; 
  ;; Goal: Laverne must have a golden key
  ;; Difficulty: Hard (12+ actions)
  ;; Skills: unlock mechanic, multi-character coordination
  ;; 
  ;; The golden key is in the past vault (locked).
  ;; The vault key is in the present museum.
  ;; Bernard gets vault key -> sends to Hoagie.
  ;; Hoagie unlocks vault -> gets golden key.
  ;; Hoagie sends golden key to Laverne.
  ;; ===========================================

  (:objects
    ;; Locations - Past
    bathroom-past vault-past - location
    ;; Locations - Present
    bathroom-present museum-present - location
    ;; Locations - Future
    bathroom-future - location
    ;; Items
    vault-key golden-key - item
  )

  (:init
    ;; Character epochs
    (char-in-epoch hoagie past)
    (char-in-epoch bernard present)
    (char-in-epoch laverne future)
    
    ;; Location epochs
    (loc-in-epoch bathroom-past past)
    (loc-in-epoch vault-past past)
    (loc-in-epoch bathroom-present present)
    (loc-in-epoch museum-present present)
    (loc-in-epoch bathroom-future future)
    
    ;; Starting positions
    (at hoagie bathroom-past)
    (at bernard bathroom-present)
    (at laverne bathroom-future)
    
    ;; ChronoJohns
    (has-chronojohn bathroom-past)
    (has-chronojohn bathroom-present)
    (has-chronojohn bathroom-future)
    
    ;; Vault is locked, golden key inside
    (locked vault-past)
    (in golden-key vault-past)
    (item-locked-in golden-key vault-past)
    
    ;; Vault key in museum
    (in vault-key museum-present)
    (is-prison-key vault-key)
    
    ;; Active character
    (active bernard)
  )

  (:goal
    (has laverne golden-key)
  )
)