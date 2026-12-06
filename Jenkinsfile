// Pipeline CI/CD — Real-Time Urban Mobility Intelligence
// Checkout -> Préparation -> Tests -> SonarQube + Quality Gate -> Build Docker
// -> Publication Docker Hub -> Déploiement Kubernetes (VPS) -> Vérification.
//
// Prérequis Jenkins (détaillés dans docs/jenkins.md, aucune valeur secrète ici) :
//   plugins     : Pipeline, Git, GitHub, Docker Pipeline, SonarQube Scanner, SSH Agent, JUnit, Timestamper
//   outil       : SonarQube Scanner nommé « SonarScanner »
//   serveur     : SonarQube nommé « SonarQube » (token stocké dans Jenkins)
//   credentials : dockerhub-credentials (Username + Access Token Docker Hub)
//                 vps-ssh-key           (SSH Username with private key, utilisateur du VPS)

pipeline {
    agent any

    parameters {
        string(name: 'DOCKERHUB_NAMESPACE', defaultValue: 'ongolo', description: 'Compte Docker Hub qui reçoit les images')
        string(name: 'VPS_HOST', defaultValue: 'CHANGE_ME_VPS_IP', description: 'Adresse IP ou nom DNS du VPS (cluster K3s)')
        string(name: 'VPS_USER', defaultValue: 'deploy', description: 'Utilisateur SSH du VPS (kubectl configuré)')
        string(name: 'APP_URL', defaultValue: 'http://CHANGE_ME_VPS_IP', description: 'URL publique (Ingress) pour la vérification')
        booleanParam(name: 'DEPLOY', defaultValue: true, description: 'Déployer sur le cluster après publication')
    }

    triggers {
        githubPush()                 // webhook GitHub -> Jenkins
        pollSCM('H/5 * * * *')       // filet de sécurité si le webhook n'est pas joignable
    }

    options {
        timestamps()
        disableConcurrentBuilds()
        buildDiscarder(logRotator(numToKeepStr: '20'))
        timeout(time: 60, unit: 'MINUTES')
    }

    environment {
        PYTHON_IMAGE = 'python:3.13-slim'
        IMAGES = 'mobility-backend mobility-pipeline mobility-frontend'
        K8S_NAMESPACE = 'mobility'
        REMOTE_DIR = 'mobility-deploy'
    }

    stages {
        stage('Checkout') {
            steps {
                checkout scm
                script {
                    env.SHORT_COMMIT = sh(returnStdout: true, script: 'git rev-parse --short=8 HEAD').trim()
                    env.IMAGE_TAG = "${env.BUILD_NUMBER}-${env.SHORT_COMMIT}"
                    env.WORK_BRANCH = (env.BRANCH_NAME ?: env.GIT_BRANCH ?: 'dev').replaceFirst('^origin/', '')
                    currentBuild.displayName = "#${env.BUILD_NUMBER} ${env.WORK_BRANCH} ${env.SHORT_COMMIT}"
                }
                sh 'git remote -v && git log -1 --oneline'
                echo "Branche : ${env.WORK_BRANCH} | tag des images : ${env.IMAGE_TAG}"
            }
        }

        stage('Préparation') {
            agent { docker { image "${PYTHON_IMAGE}"; reuseNode true } }
            environment { HOME = "${WORKSPACE}"; PIP_CACHE_DIR = "${WORKSPACE}/.pip-cache" }
            steps {
                sh '''
                    python -m venv .venv
                    . .venv/bin/activate
                    pip install --upgrade pip
                    pip install -r requirements.txt
                    mkdir -p reports && pip freeze > reports/pip-freeze.txt
                '''
            }
        }

        stage('Tests') {
            agent { docker { image "${PYTHON_IMAGE}"; reuseNode true } }
            environment { HOME = "${WORKSPACE}" }
            steps {
                sh '''
                    . .venv/bin/activate
                    mkdir -p reports
                    python -m pytest --cov --cov-report=xml:coverage.xml \
                        --cov-report=html:reports/htmlcov --cov-report=term \
                        --junitxml=reports/junit.xml
                '''
            }
            post {
                always {
                    junit allowEmptyResults: false, testResults: 'reports/junit.xml'
                    archiveArtifacts artifacts: 'coverage.xml,reports/**', allowEmptyArchive: true
                }
            }
        }

        stage('Analyse SonarQube') {
            steps {
                script {
                    def scannerHome = tool 'SonarScanner'
                    withSonarQubeEnv('SonarQube') {
                        sh "${scannerHome}/bin/sonar-scanner -Dsonar.projectVersion=${env.IMAGE_TAG} -Dsonar.scm.revision=${env.GIT_COMMIT}"
                    }
                }
            }
        }

        stage('Quality Gate') {
            steps {
                // Le webhook SonarQube -> Jenkins (/sonarqube-webhook/) renvoie le statut.
                // abortPipeline: true => le pipeline échoue si le Quality Gate n'est pas « Passed ».
                timeout(time: 10, unit: 'MINUTES') {
                    waitForQualityGate abortPipeline: true
                }
            }
        }

        stage('Build Docker') {
            parallel {
                stage('backend') {
                    steps { sh "docker build --pull -f backend/Dockerfile --build-arg APP_VERSION=${IMAGE_TAG} --build-arg VCS_REF=${GIT_COMMIT} -t ${params.DOCKERHUB_NAMESPACE}/mobility-backend:${IMAGE_TAG} ." }
                }
                stage('pipeline') {
                    steps { sh "docker build --pull -f data_pipeline/Dockerfile --build-arg APP_VERSION=${IMAGE_TAG} --build-arg VCS_REF=${GIT_COMMIT} -t ${params.DOCKERHUB_NAMESPACE}/mobility-pipeline:${IMAGE_TAG} ." }
                }
                stage('frontend') {
                    steps { sh "docker build --pull -f frontend/Dockerfile --build-arg APP_VERSION=${IMAGE_TAG} --build-arg VCS_REF=${GIT_COMMIT} -t ${params.DOCKERHUB_NAMESPACE}/mobility-frontend:${IMAGE_TAG} ." }
                }
            }
        }

        stage('Publication Docker Hub') {
            steps {
                withCredentials([usernamePassword(credentialsId: 'dockerhub-credentials',
                                                  usernameVariable: 'DH_USER', passwordVariable: 'DH_TOKEN')]) {
                    // Guillemets simples : le secret n'est jamais interpolé par Groovy ni affiché.
                    sh 'echo "$DH_TOKEN" | docker login -u "$DH_USER" --password-stdin'
                }
                sh '''
                    for image in $IMAGES; do
                        docker push "$DOCKERHUB_NAMESPACE/$image:$IMAGE_TAG"
                        if [ "$WORK_BRANCH" = "dev" ] || [ "$WORK_BRANCH" = "main" ]; then
                            docker tag "$DOCKERHUB_NAMESPACE/$image:$IMAGE_TAG" "$DOCKERHUB_NAMESPACE/$image:latest"
                            docker push "$DOCKERHUB_NAMESPACE/$image:latest"
                        fi
                    done
                '''
            }
        }

        stage('Déploiement Kubernetes') {
            when {
                allOf {
                    expression { params.DEPLOY }
                    expression { env.WORK_BRANCH in ['dev', 'main'] }
                }
            }
            steps {
                sshagent(credentials: ['vps-ssh-key']) {
                    sh '''
                        SSH="ssh -o StrictHostKeyChecking=accept-new -o ConnectTimeout=15"
                        TARGET="$VPS_USER@$VPS_HOST"
                        # Copie des manifests, scripts et configurations de supervision (aucun secret).
                        tar czf - k8s scripts monitoring database/cassandra \
                          | $SSH "$TARGET" "rm -rf ~/$REMOTE_DIR.new && mkdir -p ~/$REMOTE_DIR.new && tar xzf - -C ~/$REMOTE_DIR.new && rm -rf ~/$REMOTE_DIR && mv ~/$REMOTE_DIR.new ~/$REMOTE_DIR"
                        $SSH "$TARGET" "cd ~/$REMOTE_DIR && DOCKERHUB_NAMESPACE=$DOCKERHUB_NAMESPACE K8S_NAMESPACE=$K8S_NAMESPACE ./scripts/deploy.sh $IMAGE_TAG"
                    '''
                }
            }
        }

        stage('Vérification') {
            when {
                allOf {
                    expression { params.DEPLOY }
                    expression { env.WORK_BRANCH in ['dev', 'main'] }
                }
            }
            steps {
                sshagent(credentials: ['vps-ssh-key']) {
                    sh '''
                        ssh -o StrictHostKeyChecking=accept-new "$VPS_USER@$VPS_HOST" \
                          "kubectl -n $K8S_NAMESPACE get deploy,statefulset,pods,svc,pvc,endpoints,ingress -o wide && \
                           kubectl -n $K8S_NAMESPACE exec cassandra-0 -- nodetool status mobility"
                    '''
                }
                sh '''
                    for i in $(seq 1 20); do
                        if curl -fsS "$APP_URL/api/health" -o health.json; then break; fi
                        echo "API pas encore joignable (tentative $i/20)"; sleep 10
                    done
                    cat health.json
                    grep -q "\\"version\\":\\"$IMAGE_TAG\\"" health.json || { echo "La version déployée ne correspond pas à $IMAGE_TAG"; exit 1; }
                    curl -fsS -o /dev/null -w "Dashboard : HTTP %{http_code}\\n" "$APP_URL/"
                '''
            }
        }
    }

    post {
        always {
            sh 'docker logout || true'
            sh '''
                for image in $IMAGES; do
                    docker image rm "$DOCKERHUB_NAMESPACE/$image:$IMAGE_TAG" "$DOCKERHUB_NAMESPACE/$image:latest" 2>/dev/null || true
                done
            '''
        }
        success {
            echo "Version ${env.IMAGE_TAG} testée, analysée, publiée et déployée."
        }
        failure {
            echo 'Échec du pipeline : consulter l’étape en rouge (tests, Quality Gate, build, push ou rollout).'
        }
    }
}
