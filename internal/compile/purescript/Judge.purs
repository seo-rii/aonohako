module Judge (readInt, readLine, readAll) where

import Effect (Effect)

foreign import readInt :: Effect Int
foreign import readLine :: Effect String
foreign import readAll :: Effect String
