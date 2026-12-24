import {useTranslation} from 'react-i18next';
import {Route, HashRouter as Router, Routes} from 'react-router-dom';
import Message from './components/Message';
import MessageProvider from './components/MessageProvider';

import {ROOT_URL, SUCCESS_URL} from './common/routes';
import GameOverview from './components/GameOverview';
import RosterOverview from './components/RosterOverview';
import NavigationBar from './components/NavigationBar';

function App() {
  const {t} = useTranslation();
  return (
    <>
      <NavigationBar />
      <div className='container pb-5'>
        <MessageProvider>
          <Router>
            <div>
              <Routes>
                <Route path={ROOT_URL} element={<GameOverview />} />
                <Route
                  path={`${ROOT_URL}gameday/:gamedayId`}
                  element={<GameOverview />}
                />
                <Route
                  path={`/team/:teamId/gameday/:gamedayId`}
                  element={<RosterOverview />}
                />
                <Route
                  path={SUCCESS_URL}
                  element={
                    <div>
                      <main style={{padding: '1rem'}}>
                        <p>{t('ui:app.passcheckSuccess')}</p>
                      </main>
                    </div>
                  }
                />
              </Routes>
            </div>
          </Router>
          <div className='mt-2'>
            <Message />
          </div>
        </MessageProvider>
      </div>
    </>
  );
}

export default App;
