(define (problem level-05-vacuum)
  (:domain dott)

  ;; ===========================================
  ;; LEVEL 5: The Constitutional Vacuum
  ;; 
  ;; Goal: Amendment in constitution
  ;; Difficulty: Boss (20+ actions)
  ;; Skills: Everything combined
  ;; 
  ;; To pass the amendment:
  ;; 1. Bernard finds the draft document (present, locked in safe)
  ;; 2. Bernard needs safe key from Laverne (future)
  ;; 3. Laverne can only get safe key if tree exists (need to plant first)
  ;; 4. Hoagie plants tree, Laverne gets key, sends to Bernard
  ;; 5. Bernard gets document, sends to Hoagie
  ;; 6. Hoagie convinces founder with document
  ;; 7. Amendment in constitution!
  ;; ===========================================

  (:objects
    ;; Locations - Past
    bathroom-past garden-past congress-past - location
    ;; Locations - Present
    bathroom-present office-present - location
    ;; Locations - Future
    bathroom-future park-future - location
    ;; Items
    sapling safe-key document - item
  )

  (:init
    ;; Character epochs
    (char-in-epoch hoagie past)
    (char-in-epoch bernard present)
    (char-in-epoch laverne future)
    
    ;; Location epochs
    (loc-in-epoch bathroom-past past)
    (loc-in-epoch garden-past past)
    (loc-in-epoch congress-past past)
    (loc-in-epoch bathroom-present present)
    (loc-in-epoch office-present present)
    (loc-in-epoch bathroom-future future)
    (loc-in-epoch park-future future)
    
    ;; Starting positions
    (at hoagie bathroom-past)
    (at bernard bathroom-present)
    (at laverne bathroom-future)
    
    ;; ChronoJohns
    (has-chronojohn bathroom-past)
    (has-chronojohn bathroom-present)
    (has-chronojohn bathroom-future)
    
    ;; Sapling in garden (past)
    (in sapling garden-past)
    (is-sapling sapling)
    
    ;; Safe key appears in park only if tree exists
    ;; We model this: key is locked behind park-future, unlocked by tree-exists
    (in safe-key park-future)
    (item-locked-in safe-key park-future)
    (locked park-future)
    
    ;; Document locked in office (present)
    (in document office-present)
    (item-locked-in document office-present)
    (locked office-present)
    (is-prison-key safe-key)
    (is-document document)
    
    ;; Active character
    (active hoagie)
  )

  (:goal
    (amendment-in-constitution)
  )
)